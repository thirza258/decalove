# DecaLove Android

Native Kotlin/Compose client for the DecaLove API in this repository. The backend owns
the story; the app owns presentation, local reading cache and device settings.

See [docs/ANDROID.md](../docs/ANDROID.md) for the verified endpoint contract, playback
rules, backend capability gaps, release signing and test commands.

Quick start:

```bash
cd android
./gradlew :app:assembleDebug
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

Debug builds point at `http://10.0.2.2:8000/api/v1/`, which is the Android emulator's
route to the host machine. Start the API with:

```bash
cd ../api
.venv/bin/uvicorn app.main:app --reload --port 8000
```

The release workflow is `.github/workflows/release.yml`.