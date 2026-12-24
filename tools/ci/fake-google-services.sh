#!/bin/bash
# Writes a placeholder app/google-services.json so branch builds (which get no
# secrets) can compile. The google-services plugin only checks the shape and
# the package name; an APK built with this can't receive pushes.
set -euo pipefail
cat > app/google-services.json <<'JSON'
{
  "project_info": {
    "project_number": "000000000000",
    "project_id": "ci-placeholder",
    "storage_bucket": "ci-placeholder.appspot.com"
  },
  "client": [{
    "client_info": {
      "mobilesdk_app_id": "1:000000000000:android:0000000000000000",
      "android_client_info": { "package_name": "com.stanelie.transmote2" }
    },
    "oauth_client": [],
    "api_key": [{ "current_key": "AIzaSyA-ci-placeholder-not-a-real-key00" }],
    "services": { "appinvite_service": { "other_platform_oauth_client": [] } }
  }],
  "configuration_version": "1"
}
JSON
