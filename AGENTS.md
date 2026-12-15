# SKiDL PCB agent

Follow `.cursor/rules/skidl-pcb.mdc`.

For board work, read and follow the matching skill:

- `.cursor/skills/pcb-circuit/SKILL.md`
- `.cursor/skills/skidl-board/SKILL.md`
- `.cursor/skills/pcb-layout/SKILL.md`
- `.cursor/skills/pcb-verify/SKILL.md`

Before calling a board finished or exporting Gerbers:

```bash
python3 -m skidl_pcb.verify boards/<name>
python3 -m skidl_pcb.verify boards/<name> --export-gerbers
```
