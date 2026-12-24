using UnrealBuildTool;

public class WashPigsTarget : TargetRules
{
	public WashPigsTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Game;
		DefaultBuildSettings = BuildSettingsVersion.Latest;
		IncludeOrderVersion = EngineIncludeOrderVersion.Latest;
		ExtraModuleNames.Add("WashPigs");
	}
}
