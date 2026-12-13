# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2023, The SPA Studios. All rights reserved.

import bpy

from ..sync.core import get_sync_settings, refresh_sync

from ..utils import register_classes, unregister_classes


class WM_OT_timeline_sync_toggle(bpy.types.Operator):
    bl_idname = "wm.timeline_sync_toggle"
    bl_label = "Toggle Timeline Synchronization"
    bl_description = "Toggle Timeline Synchronization System"
    bl_options = set()

    def execute(self, context: bpy.types.Context):
        sync_settings = get_sync_settings()
        if not sync_settings.enabled and not context.sequencer_scene:
            self.report({"WARNING"}, "Select a sequencer scene before enabling sync")
            return {"CANCELLED"}
        sync_settings.enabled = not sync_settings.enabled
        if sync_settings.enabled:
            refresh_sync(context)

        return {"FINISHED"}


class WM_OT_timeline_sync_play_master(bpy.types.Operator):
    bl_idname = "wm.timeline_sync_play_master"
    bl_label = "Play Master Scene"
    bl_description = "Toggle playback of master scene"
    bl_options = set()

    bl_keymaps = [
        {
            "space_type": "EMPTY",
            "category_name": "Frames",
            "key": "SPACE",
            "shift": True,
        }
    ]

    @classmethod
    def poll(cls, context: bpy.types.Context):
        return context.sequencer_scene is not None

    def execute(self, context: bpy.types.Context):
        # Trigger playback on master scene using context override.
        with context.temp_override(
            scene=context.sequencer_scene,
        ):
            bpy.ops.screen.animation_play(sync=True)
        return {"FINISHED"}


classes = (
    WM_OT_timeline_sync_toggle,
    WM_OT_timeline_sync_play_master,
)


def register():
    register_classes(classes)


def unregister():
    unregister_classes(classes)
