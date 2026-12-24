using UnrealBuildTool;

public class WashPigsEditorTarget : TargetRules
{
	public WashPigsEditorTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Editor;
		DefaultBuildSettings = BuildSettingsVersion.Latest;
		IncludeOrderVersion = EngineIncludeOrderVersion.Latest;
		ExtraModuleNames.Add("WashPigs");
	}
}
