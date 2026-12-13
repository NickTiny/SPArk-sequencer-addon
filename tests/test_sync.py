# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2023, The SPA Studios. All rights reserved.

import bpy

from pytest import fixture, mark

from spa_sequencer.sync.core import (
    get_scene_strip_at_frame,
    get_sync_settings,
    on_frame_changed,
    remap_frame_value,
    unmap_frame_value,
)
from spa_sequencer.shot.core import make_meta_strip

from utils import create_shot_scene


def emulate_native_scene_time_sync(scene, depsgraph):
    """Stand-in for Blender's Sync Scene Time, which does not run in background mode."""
    workspace = bpy.context.window.workspace
    master = workspace.sequencer_scene
    if not workspace.use_scene_time_sync or scene != master:
        return
    strip, frame = get_scene_strip_at_frame(master.frame_current, master.sequence_editor)
    if not strip:
        return
    if strip.scene.frame_current != frame:
        strip.scene.frame_set(frame)
    if strip.scene_camera:
        strip.scene.camera = strip.scene_camera
    bpy.context.window.scene = strip.scene


@fixture
def basic_synced_setup():
    """
    Generate a basic setup with an edit scene and 1 shot scene of default length (250f).
    It also enables the sync system.
    Returns the edit scene and the shot strip.
    """
    sync_settings = get_sync_settings()

    # Use default scene as edit scene and create the sequence editor
    edit_scene = bpy.context.scene
    edit_scene.name = "EDIT"
    edit_scene.sequence_editor_create()

    shot_strip = create_shot_scene(edit_scene, 1, 1)

    # Setup and enable sync system
    bpy.context.window.workspace.sequencer_scene = edit_scene
    bpy.app.handlers.frame_change_post.append(emulate_native_scene_time_sync)
    sync_settings.enabled = True

    yield edit_scene, shot_strip

    bpy.app.handlers.frame_change_post.remove(emulate_native_scene_time_sync)


@fixture
def complex_synced_setup(
    basic_synced_setup,
) -> tuple[bpy.types.Scene, list[bpy.types.SceneStrip]]:
    """
    Generate a complex setup with an edit scene and 4 overlapping shots on
    different channels with a scene length of (250f).
    Returns the edit scene and the 4 shot strips.
    """
    edit_scene, shot_strip = basic_synced_setup
    shot_strip_1 = shot_strip
    shot_strip_2 = create_shot_scene(edit_scene, 2, shot_strip.left_handle)
    shot_strip_3 = create_shot_scene(edit_scene, 3, shot_strip.left_handle)
    shot_strip_4 = create_shot_scene(edit_scene, 4, shot_strip.left_handle)

    return (edit_scene, [shot_strip_1, shot_strip_2, shot_strip_3, shot_strip_4])


def test_change_edit_time(basic_synced_setup):
    edit_scene, shot_strip = basic_synced_setup

    # Shorten the strip length
    shot_strip.duration = 10

    # Change edit scene's frame within shot's boundaries
    edit_frame = 4
    edit_scene.frame_set(edit_frame)

    # Shot scene's current frame should have changed
    shot_frame = remap_frame_value(edit_frame, shot_strip)
    assert shot_strip.scene.frame_current == shot_frame

    # Change edit scene's frame outside shot's boundaries
    edit_frame = 20
    edit_scene.frame_set(edit_frame)
    # Frame should still be equal to previous value
    assert shot_strip.scene.frame_current == shot_frame


def test_disable_sync(basic_synced_setup):
    edit_scene, shot_strip = basic_synced_setup
    sync_settings = get_sync_settings()

    # Disable the synchronization system
    sync_settings.enabled = False

    # Change edit scene's frame within shot's boundaries
    shot_frame = shot_strip.scene.frame_current
    edit_scene.frame_set(4)

    # Shot frame should not have changed
    assert shot_frame == shot_strip.scene.frame_current


def test_synchronize_operator_toggles_native_sync_and_extras(basic_synced_setup):
    edit_scene, shot_strip = basic_synced_setup
    settings = get_sync_settings()
    workspace = bpy.context.window.workspace
    settings.enabled = False
    settings.active_follows_playhead = True
    settings.use_preview_range = True
    edit_scene.sequence_editor.active_strip = None
    shot_strip.scene.use_preview_range = False

    assert bpy.ops.wm.timeline_sync_toggle() == {"FINISHED"}
    assert settings.enabled
    assert workspace.use_scene_time_sync
    assert workspace.sequencer_scene == edit_scene
    assert on_frame_changed in bpy.app.handlers.frame_change_post
    assert edit_scene.sequence_editor.active_strip == shot_strip
    assert shot_strip.scene.use_preview_range

    assert bpy.ops.wm.timeline_sync_toggle() == {"FINISHED"}
    assert not settings.enabled
    assert not workspace.use_scene_time_sync


def test_enabled_is_native_sync_flag(basic_synced_setup):
    settings = get_sync_settings()
    workspace = bpy.context.window.workspace

    workspace.use_scene_time_sync = False
    assert not settings.enabled
    workspace.use_scene_time_sync = True
    assert settings.enabled


def test_handler_registered_only_when_an_extra_is_enabled():
    settings = get_sync_settings()
    settings.bidirectional = False
    settings.use_preview_range = False
    settings.active_follows_playhead = False
    assert on_frame_changed not in bpy.app.handlers.frame_change_post

    settings.active_follows_playhead = True
    assert on_frame_changed in bpy.app.handlers.frame_change_post


def test_synchronize_operator_requires_sequencer_scene():
    workspace = bpy.context.window.workspace
    workspace.sequencer_scene = None
    assert bpy.ops.wm.timeline_sync_toggle() == {"CANCELLED"}
    assert not get_sync_settings().enabled
    assert not workspace.use_scene_time_sync


@mark.parametrize("nested", [False, True])
def test_load_enables_selected_workspace_and_initializes_extras(tmp_path, nested):
    workspace = bpy.context.window.workspace
    edit_scene = bpy.context.scene
    edit_scene.name = "EDIT"
    edit_scene.sequence_editor_create()
    strip = create_shot_scene(edit_scene, 1, 1)
    if nested:
        make_meta_strip([strip], "Meta", 1, 1)
    other_edit = bpy.data.scenes.new("AAA Other Edit")
    other_edit.sequence_editor_create().strips.new_scene(
        "Other Shot", strip.scene, channel=1, frame_start=1
    )
    workspace.sequencer_scene = edit_scene
    workspace.use_scene_time_sync = False
    edit_scene.sequence_editor.active_strip = None
    strip.scene.use_preview_range = False
    path = str(tmp_path / "load.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)

    workspace = bpy.context.window.workspace
    edit_scene = bpy.data.scenes["EDIT"]
    assert workspace.sequencer_scene == edit_scene
    assert get_sync_settings().enabled
    assert workspace.use_scene_time_sync
    assert edit_scene.sequence_editor.active_strip is not None
    assert bpy.data.scenes["SHOT"].use_preview_range


def test_load_without_scene_strips_disables_sync(tmp_path):
    workspace = bpy.context.window.workspace
    workspace.sequencer_scene = bpy.context.scene
    workspace.use_scene_time_sync = True
    path = str(tmp_path / "empty.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)

    assert not get_sync_settings().enabled
    assert not bpy.context.window.workspace.use_scene_time_sync


def test_change_master_scene(basic_synced_setup):
    edit_scene, shot_strip = basic_synced_setup

    # Unset master scene
    bpy.context.window.workspace.sequencer_scene = None

    # Change edit scene's frame within shot's boundaries
    shot_frame = shot_strip.scene.frame_current
    edit_scene.frame_set(4)

    # Shot frame should not have changed
    assert shot_frame == shot_strip.scene.frame_current


def test_window_scene_sync(basic_synced_setup):
    edit_scene, shot_strip_1 = basic_synced_setup

    # Create a 2nd shot after the first one
    create_shot_scene(edit_scene, 1, shot_strip_1.right_handle)

    # Start the tests from a neutral scene
    bpy.context.window.scene = edit_scene
    edit_scene.frame_set(0)

    # Moving the edit frame to the start of each strip should
    # update window's scene accordingly.
    for strip in edit_scene.sequence_editor.strips:
        edit_scene.frame_set(strip.left_handle)
        assert bpy.context.window.scene == strip.scene
def test_bidirectional_within_shot_range(basic_synced_setup):
    edit_scene, shot_strip_1 = basic_synced_setup

    edit_scene.frame_set(shot_strip_1.left_handle)
    assert bpy.context.window.scene == shot_strip_1.scene
    offset = 1
    shot_strip_1.scene.frame_set(shot_strip_1.scene.frame_current + offset)
    assert edit_scene.frame_current == shot_strip_1.left_handle + offset


def test_bidirectional_outside_shot_range(basic_synced_setup):
    edit_scene, shot_strip_1 = basic_synced_setup
    edit_scene.frame_set(shot_strip_1.left_handle)

    # Go outside scene's range
    shot_strip_1.scene.frame_set(shot_strip_1.scene.frame_end + 10)
    # Master time should not have been updated
    assert edit_scene.frame_current == shot_strip_1.left_handle


def test_bidirectional_outside_shot_range_to_surrounding_shots(basic_synced_setup):
    edit_scene, shot_strip_1 = basic_synced_setup
    edit_scene.frame_set(shot_strip_1.left_handle)
    # Create another Shot right after Shot 1
    shot_strip_2 = create_shot_scene(edit_scene, 1, shot_strip_1.right_handle)

    # From frame start, go outside scene's range within Shot 1 by one frame
    shot_strip_1.scene.frame_set(shot_strip_1.scene.frame_end + 1)
    # This should not update current scene, as we did not pass trough end frame
    assert bpy.context.window.scene == shot_strip_1.scene
    # Now, go to the end of Shot 1 first
    shot_strip_1.scene.frame_set(shot_strip_1.scene.frame_end)
    # Go outside scene's range within Shot 1 by one frame
    shot_strip_1.scene.frame_set(shot_strip_1.scene.frame_end + 1)
    # Master time should have been update and Shot 2 should now be the active Shot
    assert edit_scene.frame_current == shot_strip_2.left_handle
    assert bpy.context.window.scene == shot_strip_2.scene

    # Go back one frame before Shot 2 frame start
    shot_strip_2.scene.frame_set(shot_strip_2.scene.frame_start - 1)
    # Master time should have been updated and Shot 1 should not be active again
    assert edit_scene.frame_current == shot_strip_1.right_handle - 1
    assert bpy.context.window.scene == shot_strip_1.scene


def test_bidirectional_off(basic_synced_setup):
    edit_scene, shot_strip_1 = basic_synced_setup
    sync_settings = get_sync_settings()
    sync_settings.bidirectional = False

    edit_scene.frame_set(shot_strip_1.left_handle)
    shot_strip_1.scene.frame_set(shot_strip_1.scene.frame_current + 10)
    assert edit_scene.frame_current == shot_strip_1.left_handle


def test_camera_strip(basic_synced_setup):
    edit_scene, shot_strip_1 = basic_synced_setup
    shot_scene = shot_strip_1.scene

    # Create 2 cameras in the shot scene
    cam1_data = bpy.data.cameras.new(name="Cam1")
    cam1 = bpy.data.objects.new(name="Cam1", object_data=cam1_data)
    cam2_data = bpy.data.cameras.new(name="Cam2")
    cam2 = bpy.data.objects.new(name="Cam2", object_data=cam2_data)
    shot_scene.collection.objects.link(cam1)
    shot_scene.collection.objects.link(cam2)

    # Create a new strip pointing to the same scene
    shot_strip_2 = edit_scene.sequence_editor.strips.new_scene(
        name=f"{shot_scene.name}_2",
        scene=shot_scene,
        channel=1,
        frame_start=shot_strip_1.right_handle,
    )

    # Define different cameras for each strip
    shot_strip_1.scene_camera = cam1
    shot_strip_2.scene_camera = cam2

    # Go to 1st strip: the scene should be using cam1 as active camera
    edit_scene.frame_set(shot_strip_1.left_handle)
    assert shot_scene.camera == shot_strip_1.scene_camera == cam1
    # Go to 2n strip: the scene should be using cam1 as active camera
    edit_scene.frame_set(shot_strip_2.left_handle)
    assert shot_scene.camera == shot_strip_2.scene_camera == cam2


def test_skip_muted_strips(complex_synced_setup):
    edit_scene, shots = complex_synced_setup

    # Test Strip 4 is active
    edit_scene.frame_set(1)
    assert bpy.context.window.scene == shots[3].scene

    # Mute Channel 4 and check if Strip 3 is active
    edit_scene.sequence_editor.channels[4].mute = True
    edit_scene.frame_set(2)
    assert bpy.context.window.scene == shots[2].scene

    #  Mute Strip 3 and check if Strip 2 is active
    shots[2].mute = True
    edit_scene.frame_set(3)
    assert bpy.context.window.scene == shots[1].scene


def test_active_follows_playhead(basic_synced_setup):
    edit_scene, shot_strip_1 = basic_synced_setup

    edit_scene.sequence_editor.active_strip = shot_strip_1

    sync_settings = get_sync_settings()
    sync_settings.active_follows_playhead = True

    shot_strip_2 = create_shot_scene(edit_scene, 1, shot_strip_1.right_handle + 1)

    edit_scene.frame_set(shot_strip_2.left_handle)
    assert edit_scene.sequence_editor.active_strip == shot_strip_2


def test_extras_applied_when_handler_receives_window_scene(basic_synced_setup):
    """C operators changing the master time (e.g strip jump) trigger handlers with
    the window's scene instead of the master scene."""
    edit_scene, shot_strip_1 = basic_synced_setup
    shot_strip_2 = create_shot_scene(edit_scene, 1, shot_strip_1.right_handle)
    bpy.context.window.scene = shot_strip_1.scene
    edit_scene.sequence_editor.active_strip = shot_strip_1
    shot_strip_2.scene.use_preview_range = False

    # Change master time without any handler call, then call the handler as Blender does.
    edit_scene.frame_current = shot_strip_2.left_handle
    on_frame_changed(shot_strip_1.scene, None)

    assert edit_scene.sequence_editor.active_strip == shot_strip_2
    assert shot_strip_2.scene.use_preview_range


def test_sync_meta_strip(basic_synced_setup):
    """Test that sync resolves scene and frame correctly through nested meta strips."""
    edit_scene, shot_strip_1 = basic_synced_setup
    shot_strip_2 = create_shot_scene(edit_scene, 1, shot_strip_1.right_handle)

    # Nest shot_strip_2 inside inner_meta, then inner_meta inside outer_meta
    inner_meta = make_meta_strip([shot_strip_2], "INNER", shot_strip_2.left_handle, 1)
    outer_meta = make_meta_strip([inner_meta], "OUTER", inner_meta.left_handle, 1)

    bpy.context.window.scene = edit_scene
    edit_scene.frame_set(0)

    # Sync resolves the bare scene strip
    edit_frame = shot_strip_1.left_handle
    edit_scene.frame_set(edit_frame)
    assert bpy.context.window.scene == shot_strip_1.scene
    assert shot_strip_1.scene.frame_current == remap_frame_value(
        edit_frame, shot_strip_1
    )
    # Sync resolves through both meta strips to shot_strip_2's scene
    edit_frame = outer_meta.left_handle
    edit_scene.frame_set(edit_frame)
    assert bpy.context.window.scene == shot_strip_2.scene
    assert shot_strip_2.scene.frame_current == remap_frame_value(
        edit_frame, shot_strip_2
    )


def test_strip_jump_next(basic_synced_setup):
    """Ensure the custom `sequence.strip_jump_viewport` operator moves master frame to next strip."""    
    edit_scene, shot_strip_1 = basic_synced_setup

    shot_strip_2 = create_shot_scene(edit_scene, 1, shot_strip_1.right_handle)

    # Start from the first shot
    edit_scene.frame_set(shot_strip_1.left_handle)

    # Invoke our operator to jump to the next strip (using offset)
    bpy.ops.sequence.strip_jump_viewport(next=True)

    # Master scene should now be at the second shot's start
    assert edit_scene.frame_current == shot_strip_2.left_handle

def test_strip_jump_previous(basic_synced_setup):
    """Ensure the custom `sequence.strip_jump_viewport` operator moves master frame to previous strip."""
    edit_scene, shot_strip_1 = basic_synced_setup

    shot_strip_2 = create_shot_scene(edit_scene, 1, shot_strip_1.left_handle)

    edit_scene.frame_set(shot_strip_2.left_handle)
    assert edit_scene.sequence_editor.active_strip == shot_strip_2


def test_remap_frame_value_content_trim(basic_synced_setup):
    _, shot_strip = basic_synced_setup
    shot_strip.content_trim_start = 10
    # The first visible frame shows the scene frame after the trimmed ones.
    assert (
        remap_frame_value(shot_strip.frame_final_start, shot_strip)
        == shot_strip.scene.frame_start + 10
    )


def test_unmap_frame_value_roundtrip(basic_synced_setup):
    _, shot_strip = basic_synced_setup
    shot_strip.content_trim_start = 5
    for frame in (shot_strip.left_handle, shot_strip.left_handle + 7):
        assert unmap_frame_value(remap_frame_value(frame, shot_strip), shot_strip) == frame
