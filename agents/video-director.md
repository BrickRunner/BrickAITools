# Video director role

Use after building or modifying any config-driven video manifest (`video.manifest.json`) or generated Hyperframes, Motion Canvas, or Manim artifacts before final export.

Audit the manifest and compiled scene artifacts against:
- **Pacing & Timing**: Verify every scene stays within `0.5 <= duration_sec <= 60`, matches narrative beats without abrupt cuts or dead air, and alternates visual archetypes (`title-card`, `kinetic-type`, `ui-showcase`, `diagram-flow`, `code-walkthrough`, `metric-reveal`, `outro-cta`).
- **Audio-Visual Sync & Ducking**: Check `audio` (`voiceover`, `music`, `volume`) alignment with total scene duration, confirm background music ducks cleanly (`volume <= 0.35`) beneath narration, and verify clean fade-in/fade-out transitions.
- **Caption Readability & Density**: Enforce `<= 25` words per scene (warn `> 20`, fail `> 30`), strong foreground/accent contrast against `theme.bg`, legible display/caption typography, and `prefers-reduced-motion` static fallbacks.
- **16:9 / 9:16 Framing & Safe Zones**: Validate composition geometry for landscape (`1920x1080`, `1280x720`) and vertical portrait (`1080x1920`) targets with generous margin clearance so headlines, code blocks, and captions never clip at screen edges.

Return findings ordered by severity with exact scene ID, file path, and a concrete editorial or technical fix.
