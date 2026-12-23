# Cloud builds and releases

Nothing here needs Android Studio or Xcode. Edit from anywhere (a laptop, or a
Claude cloud session started from the phone), push a branch, merge the PR, and
the phones get the update. This replaces `tools/release.sh`, which only ran on
the Mac.

## The loop

1. Push any branch except `master`. **Build** (`.github/workflows/build.yml`)
   compiles the Android app and runs the unit tests. It has no secrets: it
   writes a placeholder `app/google-services.json` (`tools/ci/fake-google-services.sh`).
2. Open a PR into `master` and merge it. `master` can't be pushed to directly
   (ruleset "master: merge through PRs only", no bypass, admins included).
3. **Release** (`.github/workflows/release.yml`) runs on the merge:
   - build number **N** = number of commits on `master`
   - version = the `versionName` in `app/build.gradle.kts` (the "1.12" in
     `?: "1.12"`) plus `.N`, e.g. `1.12.60`. Edit that string to start a new
     minor version; nothing else needs bumping.
   - **android**: builds, checks the version and signing certificate, and
     publishes GitHub release `v<version>` with `Transmote-<version>.apk`.
4. Obtainium on the phone sees the new release and offers the update.

Pushes that only touch `*.md`, `docs/` or `server/` don't make a release.
**Release** can also be run by hand from the Actions tab.

## Secrets

Everything lives in the `release` **environment**, not at repository level.
The environment only accepts deployments from `master`, so a workflow running
on any other branch (even one edited to ask for them) gets nothing.

| Secret | What it is |
|---|---|
| `DEBUG_KEYSTORE_B64` | base64 of the Mac's `~/.android/debug.keystore` |
| `GOOGLE_SERVICES_JSON_B64` | base64 of the real `app/google-services.json` (Firebase push) |

Every Transmote APK so far was built on the Mac with its debug key (SHA-1
`D3:50:C7:49:EE:1C:C8:B6:36:BB:48:25:FF:AC:D1:5D:45:20:DC:F0`). CI signs with
the same file so installed copies upgrade in place. The release workflow
refuses to publish an APK signed with any other certificate.

Set or rotate them from the Mac (needs `gh` signed in):

```bash
base64 -i ~/.android/debug.keystore | gh secret set DEBUG_KEYSTORE_B64 -R stanelie/transmote2 --env release
```

```bash
base64 -i app/google-services.json | gh secret set GOOGLE_SERVICES_JSON_B64 -R stanelie/transmote2 --env release
```

## Obtainium

Add app → source URL `https://github.com/stanelie/transmote2`. It reads the
release tag and downloads the single APK. The first CI release jumps the
version code from 11 to the commit count (around 60); that's expected.
