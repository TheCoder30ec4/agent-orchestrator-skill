# GitHub repo flow (v2, opt-in)

Give the orchestrator a repo, or run it in a clone with a GitHub `origin`. It then asks whether to enable the repo flow. With no repo, or if you say no, everything works as it did before v2.

Requires `git` and `gh` 2.40.0 or newer, logged in (`gh auth login`). Admin rights on the repo are needed to apply settings. Details are in `plugin/skills/orchestrate/reference/environments.md`. The maintainer design notes are in [design/v2-design.md](design/v2-design.md).

- [How it works](#how-it-works)
- [Agent commit identity](#agent-commit-identity)
- [Pokemon names](#pokemon-names)
- [Avatar images](#avatar-images)
- [Guard](#guard)

## How it works

1. **Phase R:** `git detect` (greenfield or brownfield), a deploy interview, a dry repo plan and a deploy plan. Your plan approval is the yes for those exact commands.
2. **PR loop per task:** the author branches and runs `pr open`. A different reviewer agent runs `pr review`. Fix rounds repeat (after `max_review_rounds` it asks you). Then `pr status` runs until the gate is ready, and `pr merge` follows. The gate is the `orch/review` status plus the required checks (`ci`, `codeql`).
3. **Main health:** `git health` runs after merges and before closing. Failures become `main-guardian` tasks.
4. **Deploy:** merging triggers the generated workflow, which waits for your approval in GitHub. The orchestrator never approves or triggers a deploy, and it never sees a secret. You run `gh secret set` yourself (see `plugin/skills/orchestrate/reference/deploy.md`).

```bash
orch() { python3 plugin/skills/orchestrate/scripts/orch.py "$@"; }
orch git detect                                  # read-only, always available
orch git plan                                    # dry run
orch deploy plan --answers answers.json          # print only
orch pr status --all
```

## Agent commit identity

Each agent commits as `<Pokemon> <agent> agent` (for example `Pikachu reviewer agent`). The email is your own, plus-addressed (`you+api@example.com`, from `git config user.email`). Mail stays deliverable and each agent is a distinct author. Run `orch git identity [AGENT]` to see the name, email and `commit_flags`. `task start` prints them too, and the orchestrator passes them to each agent. Commits use conventional messages plus an `Orch-Task` trailer and no Claude co-author trailer.

GitHub links a commit to an account by email. Plus addresses are not linked unless you add them to your account, so the commit shows the agent's name with a default avatar. For an agent to have its own avatar, set `git.agent_emails` to an address of a separate account (for example a bot account). With `git.agent_email_mode: "same"`, every agent appears as your own account. Squash merges keep agent credit through `Co-authored-by` trailers. `merge_method: rebase` keeps the authors on main. Set `git.agent_identity: false` to switch this off.

## Pokemon names

Pokemon names show in the team tree, the status table and each agent's label, with or without the repo flow. Commits use them only with the repo flow. The Pokemon comes from the agent's role (`reviewer` is Pikachu, `backend` is Machamp, `architect` is Alakazam, and so on). An agent with no mapped role gets a stable pick from a pool, never the same one as a teammate. Override it per agent with `git.agent_pokemon` (`{"api": "Gengar"}`), or change the template with `git.agent_name_format` (`{pokemon}`, `{owner}`, `{agent}`). `git identity` also prints `pokemon` and `dex`.

## Avatar images

`python3 scripts/fetch_pokemon_sprites.py --all` downloads the official artwork to `~/.claude/orchestrator/avatars/<pokemon>.png`. Use `--pokemon NAME...` for a few, or `--dry-run` to print the URLs.

Nothing displays or uploads these files for you. Upload one yourself as the profile picture of the account an agent commits as. GitHub does not document that registering plus addresses at Gravatar changes commit avatars, so do not rely on it. The artwork is owned by Nintendo / Game Freak. It is for personal avatar use only and is kept out of this repo: the script refuses a destination inside the checkout.

## Guard

A Bash guard blocks force-push, pushes to the base branch and raw `gh pr merge`. It is a seatbelt. The real enforcement is the GitHub ruleset and the environment reviewers.
