# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2023, The SPA Studios. All rights reserved.

"""
Timeline Synchronization.

Scene and time synchronization is done by Blender's native "Sync Scene Time"
(workspace.use_scene_time_sync) and the master scene is the workspace's sequencer
scene. SPArk synchronization is enabled if and only if native Sync Scene Time is
enabled for the workspace: there is no separate state to keep in sync.

On top of it, a frame change handler applies optional extras (active strip,
preview range, bidirectional time).

Design note: handler registration
---------------------------------
The handler is registered whenever one of the extras is enabled, even if sync is
disabled: it then returns right after checking the workspaces' native flag, which
costs a few microseconds per frame change (measured: ~4us on top of ~3us for a bare
`Scene.frame_set`).

Zero cost when sync is disabled is possible (option B) by storing `enabled` as a
regular property and registering the handler only while it is True. Trade-offs:
  - Blender sends no notification when the native checkbox changes, so `enabled`
    would have to be a second flag kept in step with `use_scene_time_sync`
    (update callback + re-entrancy guard, since setting one updates the other).
  - Toggling the native checkbox would then not enable the extras: the Synchronize
    operator would become the only supported toggle.
  - The stored flag has to be reset/re-evaluated on file load, since the native
    flag is saved in the file but the stored one is not.
"""

from typing import Union, Type

import bpy

from ..utils import register_classes, unregister_classes


StripType = Type[bpy.types.Strip]

# Last master frame the extras were applied for, by sequencer scene name.
# Handlers are not told which scene's time changed: this avoids rescanning strips on
# frame changes of the strips' scenes. Only a frame value is cached, never a strip.
_extras_frames: dict[str, int] = {}


def _update_handlers(self, context=None):
    """Register the frame change handler only if one of the extras is enabled."""
    needed = (
        self.bidirectional or self.active_follows_playhead or self.use_preview_range
    )
    registered = on_frame_changed in bpy.app.handlers.frame_change_post
    if needed and not registered:
        bpy.app.handlers.frame_change_post.append(on_frame_changed)
    elif not needed and registered:
        bpy.app.handlers.frame_change_post.remove(on_frame_changed)


class TimelineSyncSettings(bpy.types.PropertyGroup):
    """Timeline Synchronization Settings."""

    @property
    def enabled(self) -> bool:
        """Whether native Sync Scene Time is enabled in the active window's workspace."""
        window = bpy.context.window
        return bool(window and window.workspace.use_scene_time_sync)

    @enabled.setter
    def enabled(self, value: bool):
        """Enable/disable synchronization in the active window's workspace and, if
        `sync_all_windows` is on, in workspaces using the same sequencer scene."""
        window = bpy.context.window
        workspaces = {window.workspace}
        if self.sync_all_windows and (scene := window.workspace.sequencer_scene):
            workspaces.update(
                w.workspace
                for w in bpy.context.window_manager.windows
                if w.workspace.sequencer_scene == scene
            )
        for workspace in workspaces:
            workspace.use_scene_time_sync = value

    bidirectional: bpy.props.BoolProperty(
        name="Bidirectional",
        description=(
            "Whether changing the active Scene's time should update "
            "the Master Scene's current frame"
        ),
        default=True,
        update=_update_handlers,
    )

    sync_all_windows: bpy.props.BoolProperty(
        name="Synchronize all Windows",
        description="Also synchronize windows using the same sequencer scene",
        default=True,
    )

    def use_preview_range_update_callback(self, context):
        # Update master strip preview range when the option is changed
        if self.use_preview_range and (strip := get_sync_master_strip()[0]):
            update_preview_range(strip)
        _update_handlers(self, context)

    use_preview_range: bpy.props.BoolProperty(
        name="Use Preview Range",
        description=(
            "Update the preview range of current strip's scene to match the useful "
            "range of this strip"
        ),
        default=True,
        update=use_preview_range_update_callback,
    )

    active_follows_playhead: bpy.props.BoolProperty(
        name="Active Follows Playhead",
        description=("Update the active strip while scrubbing the sequencer"),
        default=True,
        update=_update_handlers,
    )


def get_sync_settings() -> TimelineSyncSettings:
    """Return the TimelineSyncSettings instance."""
    return bpy.context.window_manager.timeline_sync_settings


def remap_frame_value(frame: int, scene_strip: bpy.types.SceneStrip) -> int:
    """Remap `frame` in `scene_strip`'s underlying scene reference.

    :param frame: The frame to remap
    :param scene_strip: The scene strip to remap to.
    :returns: The remapped frame value
    """
    # Source frame = scene start + timeline offset from content start + trimmed frames.
    return int(
        frame
        - scene_strip.content_start
        + scene_strip.content_trim_start
        + scene_strip.scene.frame_start
    )


def unmap_frame_value(frame: int, scene_strip: bpy.types.SceneStrip) -> int:
    """Map `frame` from `scene_strip`'s underlying scene to the edit timeline.

    This is the inverse of `remap_frame_value`.

    :param frame: The frame in the strip's scene
    :param scene_strip: The scene strip to map from.
    :returns: The frame value in the strip's sequence
    """
    return int(
        frame
        - scene_strip.scene.frame_start
        - scene_strip.content_trim_start
        + scene_strip.content_start
    )


def get_strips_at_frame(
    frame: int,
    strips: list[bpy.types.Strip],
    type_filter: Union[StripType, tuple[StripType, ...]] = None,
    skip_muted: bool = True,
) -> list[bpy.types.Strip]:
    """
    Get all strips containing the given `frame` within their final range.

    :param frame: The frame value
    :param strips: The strips to consider
    :param type_filter: Only consider strips that are instances of the given type(s)
    :param skip_muted: Whether to skip muted strips
    :returns: The subset of strips matching the given parameters
    """
    return [
        s
        for s in strips
        if (
            (not type_filter or isinstance(s, type_filter))
            and (not skip_muted or not s.mute)
            and (frame >= s.left_handle and frame < s.right_handle)
        )
    ]


def get_scene_strip_at_frame(
    frame: int,
    sequence_container: bpy.types.SequenceEditor | bpy.types.MetaStrip,
    skip_muted: bool = True,
) -> tuple[Union[bpy.types.SceneStrip, None], int]:
    """
    Get the scene strip at `frame` in `sequence_container`'s strips with the highest
    channel number.

    NOTE: This is a linear scan over the strips, called on every frame change while
    sync is enabled and from UI draw code. Measured cost: ~0.14ms for 100 strips,
    ~0.45ms for 500, ~1.8ms for 2000. If projects with thousands of strips show
    lag, test bulk reads (e.g `strips.foreach_get`) to pre-filter candidates before
    reaching for a cache: a cache needs invalidation on any strip edit/undo, which
    is what the previous implementation had to deal with. Not tested yet.

    :param frame: The frame value
    :param sequence_container: Sequence editor or metastrip containing the strips
    :param skip_muted: Exclude muted strips
    :returns: The scene strip (or None) and the frame in underlying scene's reference
    """

    strips = sequence_container.strips
    channels = sequence_container.channels

    if skip_muted:
        # Exclude strips from muted channels
        muted_channels = [idx for idx, channel in enumerate(channels) if channel.mute]
        strips = [strip for strip in strips if not strip.channel in muted_channels]

    strips = get_strips_at_frame(
        frame, strips, (bpy.types.SceneStrip, bpy.types.MetaStrip), skip_muted
    )

    if not strips:
        return None, frame
    # Sort strips by channel
    strip = sorted(strips, key=lambda x: x.channel)[-1]

    if isinstance(strip, bpy.types.MetaStrip):
        # Drop the frame value, inner metastrip timing matches outer timeline
        strip, _ = get_scene_strip_at_frame(frame, strip, skip_muted)
        if not strip:
            return None, frame

    # Help type checking: strip can only be a SceneStrip here
    assert isinstance(strip, bpy.types.SceneStrip)

    # Only consider scene strips with a valid scene
    if not strip.scene:
        return None, frame

    # Compute frame in underlying scene's reference
    return strip, remap_frame_value(frame, strip)


def get_sync_master_strip() -> tuple[Union[bpy.types.SceneStrip, None], int]:
    """
    Return the scene strip under the playhead of the active window's sequencer scene
    and the frame in its scene, if synchronization is enabled.
    """
    scene = bpy.context.sequencer_scene
    if not get_sync_settings().enabled or not scene or not scene.sequence_editor:
        return None, -1

    return get_scene_strip_at_frame(scene.frame_current, scene.sequence_editor)


def get_sync_master_strip_index() -> int:
    """Return the index of the master strip in the master scene's strips, or -1."""
    strip = get_sync_master_strip()[0]
    if not strip:
        return -1
    return strip.id_data.sequence_editor.strips_all.find(strip.name)


def update_preview_range(scene_strip: bpy.types.SceneStrip):
    """Update `scene_strip`'s scene preview range to match `scene_strip`'s range.

    :param scene_strip: The scene strip to update.
    """
    # Discard scene strip without scene
    if not scene_strip.scene:
        return

    # Ensure strip's scene is using preview range.
    # NOTE: This has to be done only if it's not the case, otherwise playback
    #       performance are degraded due to UI updates caused by this action.
    if not scene_strip.scene.use_preview_range:
        scene_strip.scene.use_preview_range = True

    # Compute and update preview range if necessary
    start = remap_frame_value(scene_strip.left_handle, scene_strip)
    end = remap_frame_value(scene_strip.right_handle, scene_strip) - 1
    if start != scene_strip.scene.frame_preview_start:
        scene_strip.scene.frame_preview_start = start
    if end != scene_strip.scene.frame_preview_end:
        scene_strip.scene.frame_preview_end = end


def refresh_sync(context: bpy.types.Context):
    """Re-evaluate the synchronization after a strip's scene or camera changed.

    Re-setting the master frame triggers native Sync Scene Time again.
    """
    scene = context.sequencer_scene
    if scene and scene.sequence_editor and get_sync_settings().enabled:
        # Force the extras to be applied again.
        _extras_frames.pop(scene.name_full, None)
        scene.frame_set(scene.frame_current)


def _propagate_scene_time(
    master_scene: bpy.types.Scene, scene: bpy.types.Scene, screen: bpy.types.Screen
):
    """Update master time when the time of the master strip's scene changed."""
    sed = master_scene.sequence_editor
    strip, _ = get_scene_strip_at_frame(master_scene.frame_current, sed)
    if not strip or strip.scene != scene:
        return

    frame = unmap_frame_value(scene.frame_current, strip)
    if frame == master_scene.frame_current:
        return

    if not (strip.left_handle <= frame < strip.right_handle):
        # Outside of the strip: only jump to a neighbouring strip when stepping
        # one frame past its boundary, and never while scrubbing or playing.
        if abs(frame - master_scene.frame_current) != 1 or (
            screen.is_scrubbing or screen.is_animation_playing
        ):
            return
        if not get_scene_strip_at_frame(frame, sed)[0]:
            return

    master_scene.frame_set(frame)


@bpy.app.handlers.persistent
def on_frame_changed(scene: bpy.types.Scene, depsgraph: bpy.types.Depsgraph):
    """Apply the extras once native Sync Scene Time has updated the scenes."""
    # Early return when context is still a restricted context
    if not isinstance(bpy.context, bpy.types.Context):
        return

    settings = None
    handled = set()
    for window in bpy.context.window_manager.windows:
        workspace = window.workspace
        master_scene = workspace.sequencer_scene
        if (
            not workspace.use_scene_time_sync
            or not master_scene
            or not master_scene.sequence_editor
        ):
            continue

        settings = settings or get_sync_settings()
        # NOTE: `scene` is not reliable to tell which scene's time changed: when the
        # master time is changed from C operators (e.g strip jump), handlers receive
        # the window's scene.
        if settings.bidirectional and scene != master_scene and window.scene == scene:
            _propagate_scene_time(master_scene, scene, window.screen)

        # Windows sharing a sequencer scene need to be handled only once.
        if master_scene in handled:
            continue
        handled.add(master_scene)

        # Skip if the master time did not change (e.g playback in a strip's scene).
        if _extras_frames.get(master_scene.name_full) == master_scene.frame_current:
            continue
        _extras_frames[master_scene.name_full] = master_scene.frame_current

        strip, _ = get_scene_strip_at_frame(
            master_scene.frame_current, master_scene.sequence_editor
        )
        if not strip:
            continue
        if settings.use_preview_range:
            update_preview_range(strip)
        if (
            settings.active_follows_playhead
            and master_scene.sequence_editor.active_strip != strip
        ):
            master_scene.sequence_editor.active_strip = strip


@bpy.app.handlers.persistent
def on_load_post(*args):
    _extras_frames.clear()
    # Auto-enable synchronization in workspaces whose sequencer scene contains
    # at least 1 scene strip, disable it otherwise (native flag is saved in files).
    for window in bpy.context.window_manager.windows:
        workspace = window.workspace
        scene = workspace.sequencer_scene
        eligible = bool(
            scene
            and scene.sequence_editor
            and any(
                isinstance(s, bpy.types.SceneStrip) and s.scene
                for s in scene.sequence_editor.strips_all
            )
        )
        workspace.use_scene_time_sync = eligible
        if eligible:
            # Trigger native sync and initialize the extras.
            scene.frame_set(scene.frame_current)
    # Settings are not saved in files: ensure handler state matches current values.
    _update_handlers(get_sync_settings())


classes = (TimelineSyncSettings,)


def register():
    register_classes(classes)

    # Store Synchronization settings on the WindowManager type
    # NOTE: this is not saved in the Blender file
    bpy.types.WindowManager.timeline_sync_settings = bpy.props.PointerProperty(
        type=TimelineSyncSettings,
        name="Timeline Synchronization Settings",
    )

    # Extras are all enabled by default.
    bpy.app.handlers.frame_change_post.append(on_frame_changed)
    # React to file opening
    bpy.app.handlers.load_post.append(on_load_post)


def unregister():
    unregister_classes(classes)

    del bpy.types.WindowManager.timeline_sync_settings
    if on_frame_changed in bpy.app.handlers.frame_change_post:
        bpy.app.handlers.frame_change_post.remove(on_frame_changed)
    bpy.app.handlers.load_post.remove(on_load_post)
