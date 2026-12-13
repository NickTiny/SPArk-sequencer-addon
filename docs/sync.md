---
title: Timeline Synchronization
nav_order: 6
---

# Timeline Synchronization Panel

`Sequencer > Side Panel > SPA.Sequencer`

The Timeline Synchronization panel is the main control panel for your SPArk Sequencer experience. Use this panel to control what sequencer timeline you want to use for synchronization and what synchronization behaviors you expect. 

![Timeline Synchronization Panel](media/timeline_sync_panel.jpg)

### Synchronize Operator
Toggle SPArk synchronization for the current workspace: Blender's *Sync Scene Time* plus the enabled advanced settings. This is the same state as the *Sync Scene Time* checkbox of the workspace, so enabling it from either place enables both. Select a sequencer scene before enabling it. When **Synchronize all Windows** is enabled, the toggle also affects windows whose workspaces use the same sequencer scene.

### Master Scene
The Master Scene selector edits the workspace's Blender sequencer scene. This is the scene that contains the scene strips you want to use for synchronization. This is also the scene that will be targeted by the [Batch Render](render.md#batch-render-panel) panel. On file load, synchronization is automatically enabled for open workspaces whose sequencer scene contains scene strips, including strips inside metastrips.

### Bidirectional
Update the current master scene time when scrubbing/playing back in the Scene Strip's Scene. For example when navigating the Action Editor / Dopesheet. 

### Use Preview Range
Set the preview range of the Scene Strip's Scene to the current range of the active strip. This will be reflected in Scene playback and can be viewed in the Action Editor/Dope Sheet

### Active Follows Playhead
Keep the current strip under the playhead as the active strip. This is useful when rapidly adjusting settings in the [strip properties editors](https://docs.blender.org/manual/en/latest/editors/properties_editor.html). For Metastrips, the inner scene strips will be set to active. 

# Scene Properties

`Sequencer > Side Panel > SPA.Sequencer`

![Timeline Properties Panel](media/timeline_props_panel.jpg)


This is a simplified version of the Scene Properties panel. This is for simple access for the Resolution, Frame Rate and Frame Range of the current Master Scene.

