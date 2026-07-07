# MultiStitch — GitHub Push Instructions

Your local MultiStitch repo has 7 commits ready to push.
A git bundle has been created at: **C:\Users\Offline\multistitch.bundle** (740 KB)

## Easiest path: Use the bundle file

The bundle file contains your **entire git history** (17 commits — the
10 already on GitHub + 7 ahead). You can transfer it to any machine via
USB, cloud drive (Google Drive, OneDrive, email attachment, etc.), then
unbundle and push.

### Step 1: Transfer the bundle
Copy `C:\Users\Offline\multistitch.bundle` to another machine.

### Step 2: On the other machine (needs git + GitHub auth)

```bash
# Clone from the bundle — gets you the entire history
mkdir csvmerge-push
cd csvmerge-push
git clone C:/path/to/multistitch.bundle csvmerge
cd csvmerge
git remote set-url origin https://github.com/pradhanv-dev/csv-merger.git
git push -u origin main
```

That's it. The push will succeed or fail with one of two errors:

### If push succeeds → DONE
Your repo at https://github.com/pradhanv-dev/csv-merger is now fully up
to date with 17 commits.

### If push fails with 403 about workflow files
Your PAT lacks the **Workflows** scope. Tell me "use the trick" and I'll:
1. Remove `.github/workflows/*.yml` from local commits
2. Push (works with Contents-only scope)
3. Re-add the workflow files locally (they'll be ready for the next push
   when you get a Workflows-scoped token)

## Alternative paths (if you don't want to use the bundle)

### Path B: Push from THIS machine with `gh` CLI (if installed)

```cmd
"C:\Program Files\GitHub CLI\gh.exe" auth login --with-token
```
(paste your PAT)

Then:
```cmd
cd C:\Users\Offline\csvmerge
"C:\Program Files\GitHub CLI\gh.exe" auth setup-git
git push -u origin main
```

### Path C: Push from this machine with PAT in URL

```cmd
cd C:\Users\Offline\csvmerge
git remote set-url origin https://x-access-token:YOUR_PAT_HERE@github.com/pradhanv-dev/csv-merger.git
git push -u origin main
```

Note: replace YOUR_PAT_HERE with your actual token. Needs Contents + Workflows
scopes, OR Contents-only and use the workflow-trick.

## After successful push

The remote will have all 17 commits. To enable the GitHub Pages demo:
- Go to https://github.com/pradhanv-dev/csv-merger/settings/pages
- Source: "Deploy from a branch" → branch: `main`, folder: `/docs`
- Save → wait ~1 minute → demo is live at https://pradhanv-dev.github.io/csv-merger/

## Rename the GitHub repo

Go to https://github.com/pradhanv-dev/csv-merger/settings → General →
"Rename repository". I cannot do this from here (you need to be logged
into github.com).