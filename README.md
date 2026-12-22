# Claude Skills

My collection of [Claude](https://claude.ai) skills. Each skill lives in its own folder.

A skill is a folder of instructions (`SKILL.md`) and, optionally, scripts that Claude loads when a task calls for it. Once a skill is added, Claude uses it on its own when a request matches, or you can run it by typing `/` and the skill's name in a chat.

## Skills

| Skill | What it does |
|---|---|
| [pdf-to-azw3](pdf-to-azw3/) | Converts a PDF ebook into a clean Kindle AZW3 with correct chapters, contents and "time left", repairs page-break damage, validates the file and renders a Kindle-screen preview |

## Using a skill

### In Claude (web or desktop)
1. Get the skill file:
   - download `<skill>.skill` from [Releases](../../releases), or
   - build it yourself: `./tools/package-skill.sh <skill>` creates `dist/<skill>.skill`
2. In Claude, open **Plugins** in the sidebar, choose **Add › Upload plugin**, and select the file. If the upload refuses a `.skill` file, rename it to `.zip`, since it's a ZIP archive.
3. In a chat, type `/` and pick the skill, or just describe the task.

### In Claude Code
Copy the skill folder into `~/.claude/skills/` for all projects, or into `.claude/skills/` inside a project.

```bash
git clone https://github.com/PialKanti/claude-skills.git
cp -r claude-skills/pdf-to-azw3 ~/.claude/skills/
```

## Repository layout

```
claude-skills/
├── README.md                 this file
├── LICENSE                   MIT
├── tools/
│   ├── package-skill.sh      builds dist/<skill>.skill for upload
│   ├── run-in-docker.sh      runs a command in the Linux test image
│   └── docker/Dockerfile     that image: Calibre, Poppler, Python, Java
└── <skill-name>/             one folder per skill
    ├── SKILL.md              instructions Claude follows (required)
    ├── README.md             for people: what it does, how to run it
    ├── requirements.txt      Python packages, if the skill has scripts
    ├── scripts/              code the skill runs
    ├── examples/             sample input for testing
    ├── tests/                automated tests, if any
    └── docs/                 images and notes used by the README
```

`examples/`, `tests/` and `docs/` stay in the repository but are left out of the packaged `.skill`, so the upload contains only what Claude needs.

## Adding a new skill

1. Create a folder named in lowercase kebab-case after what the skill does, for example `csv-to-chart`.
2. Add a `SKILL.md` whose front matter `name:` matches the folder name exactly:
   ```markdown
   ---
   name: csv-to-chart
   description: One sentence on what it does and when Claude should use it.
   ---
   ```
   Claude decides when to use a skill from its `description`, so name the task and the kinds of requests it covers.
3. Add a `README.md` for people, and put scripts in `scripts/`.
4. Add a row to the **Skills** table above.
5. Check that it packages: `./tools/package-skill.sh csv-to-chart`. The script stops if the folder name and `name:` don't match.

## Releasing

```bash
./tools/package-skill.sh --all          # builds dist/*.skill
git tag v1.0.0 && git push --tags
```
Then create a GitHub Release for the tag and attach the files from `dist/`.

## License

[MIT](LICENSE) © Pial Kanti Samadder
