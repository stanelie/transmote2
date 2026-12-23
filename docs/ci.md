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
   - **ios** (macOS runner): archives with CI's own distribution certificate,
     uploads to App Store Connect, waits for Apple to process build N, then
     hands it to the TestFlight group (`tools/asc.py`). Internal testers only;
     nothing goes to App Store review.
4. Obtainium on the phone sees the new release and offers the update;
   TestFlight does the same on the iPhone.

The branch build also compiles the iOS app for the simulator, unsigned, on a
macOS runner. That's free only because the repo is public; on a private repo
macOS minutes cost about $0.062 each, so drop that job if it ever goes private.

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
| `ASC_KEY_P8` | the App Store Connect API key `AuthKey_<ASC_KEY_ID>.p8`, as text |
| `IOS_DIST_P12_B64` | base64 of CI's Apple Distribution certificate + private key |
| `IOS_DIST_P12_PASSWORD` | that .p12's password |
| `IOS_PROFILE_B64` | base64 of the App Store provisioning profile "Transmote CI App Store" |

And environment **variables** (not secret; the IDs are in
`tools/release.conf.example` too): `ASC_KEY_ID`, `ASC_ISSUER_ID`,
`ASC_APP_ID`, `ASC_GROUP_ID`, `IOS_PROFILE_NAME`.

The API key must have the **Admin** role: lower roles can't create
certificates or profiles, and can't sign a distribution build.

### iOS signing

The Mac signs with Xcode's automatic, Apple-managed certificate, which can't
be exported, and automatic signing on a fresh CI runner would mint a new
development certificate every run. So CI has its own Apple Distribution
certificate and App Store profile, made through the API without a Mac:

```bash
python3 -I tools/ios_signing.py --out ~/transmote-ios-signing
```

(with `ASC_KEY_ID`/`ASC_ISSUER_ID` set and the .p8 in
`~/.appstoreconnect/private_keys/`). Then store its four outputs as the
secrets and the variable above. Both expire after a year: the Release run
fails at signing, and rerunning the script replaces them. Revoking the
certificate in the developer portal affects only CI.

The committed entitlement says `aps-environment = development` for Xcode's
debug builds. The release job switches it to `production` before archiving,
since that's the only value an App Store profile allows.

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
