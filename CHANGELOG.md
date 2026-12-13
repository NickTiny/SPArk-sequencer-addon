# Changelog
All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [Unreleased]

### Changed
- Synchronization now relies on Blender's *Sync Scene Time*; the internal sync update system and cached master strip were removed.
- Synchronization settings are workspace-scoped, and the master scene is the workspace's sequencer scene.

### Removed
- *Keep Grease Pencil Settings* sync option.

## [1.0.0] - 2023-01-09

Initial release.
