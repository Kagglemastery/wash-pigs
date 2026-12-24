using UnrealBuildTool;

public class WashPigs : ModuleRules
{
	public WashPigs(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
		PublicDependencyModuleNames.AddRange(new[] { "Core", "CoreUObject", "Engine", "InputCore", "ProceduralMeshComponent", "Json", "RHI", "RenderCore" });
		if (Target.bBuildEditor)
		{
			PrivateDependencyModuleNames.Add("PhysicsUtilities");
		}
	}
}
