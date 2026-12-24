#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "PigBodies.generated.h"

class USkeletalMesh;

UCLASS()
class WASHPIGS_API UPigBodies : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/** Editor only: replaces the mesh's collision with one tight convex hull per bone, so water lands on the skin. Returns the number of bodies. */
	UFUNCTION(BlueprintCallable, Category = "Pig")
	static int32 BuildBodies(USkeletalMesh* Mesh);
};
