#include "PigAnim.h"

#include "Animation/AnimInstanceProxy.h"
#include "Animation/AnimNodeBase.h"
#include "Animation/AnimSequence.h"
#include "AnimationRuntime.h"

namespace
{
	struct FPigProxy : public FAnimInstanceProxy
	{
		explicit FPigProxy(UAnimInstance* Instance) : FAnimInstanceProxy(Instance) {}

		FPigPose Pose;
		TArray<UAnimSequence*, TInlineAllocator<4>> Clips;

		virtual void PreUpdate(UAnimInstance* Instance, float DeltaSeconds) override
		{
			FAnimInstanceProxy::PreUpdate(Instance, DeltaSeconds);
			const UPigAnim* Pig = CastChecked<UPigAnim>(Instance);
			Pose = Pig->Pose;
			Clips.Reset();
			for (const TObjectPtr<UAnimSequence>& C : Pig->Clips)
			{
				Clips.Add(C);
			}
		}

		void Sample(int32 Clip, FPoseContext& Out) const
		{
			FAnimationPoseData Data(Out);
			Clips[Clip]->GetAnimationPose(Data, FAnimExtractContext(double(Pose.Time[Clip]), false, {}, true));
		}

		/** Rotate a bone about an axis of the pig's rest pose (X right, Y forward, Z up). */
		void Turn(FPoseContext& Out, FName Bone, const FVector& Axis, float Degrees) const
		{
			const FBoneContainer& Bones = Out.Pose.GetBoneContainer();
			const int32 Mesh = Bones.GetPoseBoneIndexForBoneName(Bone);
			if (Mesh == INDEX_NONE || FMath::IsNearlyZero(Degrees))
			{
				return;
			}
			const FCompactPoseBoneIndex Index = Bones.MakeCompactPoseIndex(FMeshPoseBoneIndex(Mesh));
			if (!Index.IsValid())
			{
				return;
			}
			FQuat Rest = FQuat::Identity;
			for (FCompactPoseBoneIndex I = Index; I.IsValid(); I = Bones.GetParentBoneIndex(I))
			{
				Rest = Bones.GetRefPoseTransform(I).GetRotation() * Rest;
			}
			const FQuat World(Axis, FMath::DegreesToRadians(Degrees));
			FTransform& T = Out.Pose[Index];
			T.SetRotation((T.GetRotation() * (Rest.Inverse() * World * Rest)).GetNormalized());
		}

		virtual bool Evaluate(FPoseContext& Output) override
		{
			float Total = 0.f;
			for (int32 i = 0; i < Clips.Num(); ++i)
			{
				if (Pose.Weight[i] <= 0.001f || !Clips[i])
				{
					continue;
				}
				if (Total == 0.f)
				{
					Sample(i, Output);
				}
				else
				{
					FPoseContext A(Output), B(Output);
					A = Output;
					Sample(i, B);
					FAnimationPoseData DA(A), DB(B), Out(Output);
					FAnimationRuntime::BlendTwoPosesTogether(DA, DB, Total / (Total + Pose.Weight[i]), Out);
				}
				Total += Pose.Weight[i];
			}
			if (Total == 0.f)
			{
				Output.ResetToRefPose();
			}
			const FVector X = FVector::XAxisVector, Y = FVector::YAxisVector, Z = FVector::ZAxisVector;
			Turn(Output, "spine_01", Z, -0.45f * Pose.SpineYaw);
			Turn(Output, "spine_02", Z, 0.30f * Pose.SpineYaw);
			Turn(Output, "spine_03", Z, 0.40f * Pose.SpineYaw);
			Turn(Output, "neck_01", Z, 0.5f * Pose.HeadYaw + 0.35f * Pose.SpineYaw);
			Turn(Output, "head", Z, 0.5f * Pose.HeadYaw);
			Turn(Output, "neck_01", X, 0.5f * Pose.HeadPitch);
			Turn(Output, "head", X, 0.5f * Pose.HeadPitch);
			// A shake is in the head. The neck takes up the twist and the shoulders hardly move.
			Turn(Output, "head", Y, 0.7f * Pose.HeadRoll);
			Turn(Output, "neck_01", Y, 0.25f * Pose.HeadRoll);
			Turn(Output, "spine_03", Y, 0.05f * Pose.HeadRoll);
			// The trunk leans over planted feet: the hips roll and the legs roll back.
			Turn(Output, "spine_01", Y, 0.6f * Pose.Roll);
			Turn(Output, "spine_02", Y, 0.4f * Pose.Roll + 0.5f * Pose.BellySway);
			Turn(Output, "spine_03", Y, 0.5f * Pose.BellySway);
			Turn(Output, "neck_01", Y, -0.5f * (Pose.Roll + Pose.BellySway));
			Turn(Output, "ear_01_l", Y, Pose.LeftEarSide);
			Turn(Output, "ear_02_l", Y, 1.3f * Pose.LeftEarSide);
			Turn(Output, "ear_01_r", Y, Pose.RightEarSide);
			Turn(Output, "ear_02_r", Y, 1.3f * Pose.RightEarSide);
			Turn(Output, "tail_01", X, Pose.TailLift);
			Turn(Output, "ear_01_l", X, Pose.LeftEar);
			Turn(Output, "ear_02_l", X, Pose.LeftEar);
			Turn(Output, "ear_01_r", X, Pose.RightEar);
			Turn(Output, "ear_02_r", X, Pose.RightEar);
			Turn(Output, "tail_01", Y, Pose.Tail);
			Turn(Output, "tail_02", Y, Pose.Tail);
			return true;
		}
	};
}

FAnimInstanceProxy* UPigAnim::CreateAnimInstanceProxy()
{
	return new FPigProxy(this);
}
