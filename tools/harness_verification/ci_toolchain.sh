#!/usr/bin/env bash
# Prepare the two verification tools on a disposable GitHub runner only.
# Local check-harness and check-release always use the supplied offline tools.
set -euo pipefail
: "${RUNNER_TEMP:?runner directory required}" "${GITHUB_ENV:?runner environment required}"
stage=$(mktemp -d "$RUNNER_TEMP/capstone-verification.XXXXXXXX")
case "$(uname -s)-$(uname -m)" in
    Linux-x86_64)
        platform=linux
        digest=2b7ab1ed8b92d2e6abfaf41344823b510064dbc9c0260cac73eb496ab2dea6eb ;;
    Linux-aarch64)
        platform=linux_aarch64
        digest=35471998152191ef809418ce5bf61f8fc5f209e5e3be05b48bdc4949fdb3e726 ;;
    Darwin-arm64)
        platform=darwin_aarch64
        digest=49acada8749ad1343eff1224a3d2510ac61ed53363d37b5e738e8c587e7deabd ;;
    Darwin-x86_64)
        platform=darwin
        digest=476f9dcf7bee6a070e39a6b15cab7ada48b0086bd91d6e61aa1a454d3da409ce ;;
    *)
        echo "No verified Lean build for this runner" >&2
        exit 1 ;;
esac

download() {
    curl --proto '=https' --fail --show-error --silent --location --retry 2 \
        --connect-timeout 30 --max-time 360 --output "$2" "$1"
}

# check.py verifies the JAR against the accepted 1.8.0 digests before running Java.
download https://github.com/tlaplus/tlaplus/releases/download/v1.8.0/tla2tools.jar "$stage/tla2tools.jar"
release="lean-4.36.0-$platform"
download "https://github.com/leanprover/lean4/releases/download/v4.36.0/$release.tar.zst" "$stage/lean.tar.zst"
(
    cd "$stage"
    printf '%s  lean.tar.zst\n' "$digest" | shasum -a 256 -c -
    zstd -dc lean.tar.zst | tar -xf -
    "./$release/bin/lean" --version
)
printf 'LEAN4=%s\nTLA2TOOLS_JAR=%s\n' "$stage/$release/bin/lean" "$stage/tla2tools.jar" >> "$GITHUB_ENV"
