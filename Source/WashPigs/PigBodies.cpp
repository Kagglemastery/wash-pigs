#include "PigBodies.h"

#include "Engine/SkeletalMesh.h"
#include "PhysicsEngine/PhysicsAsset.h"
#include "PhysicsEngine/SkeletalBodySetup.h"
#if WITH_EDITOR
#include "PhysicsAssetUtils.h"
#endif

int32 UPigBodies::BuildBodies(USkeletalMesh* Mesh)
{
#if WITH_EDITOR
	UPhysicsAsset* Asset = Mesh ? Mesh->GetPhysicsAsset() : nullptr;
	if (!Asset)
	{
		return 0;
	}
	for (int32 i = Asset->SkeletalBodySetups.Num() - 1; i >= 0; --i)
	{
		FPhysicsAssetUtils::DestroyBody(Asset, i);
	}
	FPhysAssetCreateParams Params;
	Params.MinBoneSize = 0.f;
	Params.bBodyForAll = true;
	Params.bWalkPastSmall = false;
	Params.GeomType = EFG_SingleConvexHull;
	Params.VertWeight = EVW_DominantWeight;
	Params.bAutoOrientToBone = false;
	Params.bCreateConstraints = false;
	Params.MaxHullVerts = 48;
	FText Error;
	if (!FPhysicsAssetUtils::CreateFromSkeletalMesh(Asset, Mesh, Params, Error, true, false))
	{
		UE_LOG(LogTemp, Error, TEXT("BuildBodies: %s"), *Error.ToString());
		return 0;
	}
	Asset->MarkPackageDirty();
	return Asset->SkeletalBodySetups.Num();
#else
	return 0;
#endif
}
