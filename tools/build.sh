#!/usr/bin/env bash
# Compile with the bundled .NET of Unreal. Set UE_ROOT if the engine is not in Program Files. Usage: tools/build.sh [target]
UE="${UE_ROOT:-/c/Program Files/Epic Games/UE_5.9}"
root="$(cd "$(dirname "$0")/.." && pwd -W)"
dotnet="$(ls -d "$UE"/Engine/Binaries/ThirdParty/DotNet/*/win-x64/dotnet.exe | tail -1)"
DOTNET_ROLL_FORWARD=LatestMajor "$dotnet" "$UE/Engine/Binaries/DotNET/UnrealBuildTool/UnrealBuildTool.dll" "${1:-WashPigsEditor}" Win64 Development "-Project=$root/WashPigs.uproject" -WaitMutex -NoHotReload
