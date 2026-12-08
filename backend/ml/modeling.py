from PIL import Image, ImageStat
import torch.nn as nn
from torchvision import models, transforms

IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]
SUPPORTED_BACKBONES = ("mobilenet_v3_small", "resnet18")


def build_classifier_model(backbone: str, num_classes: int, pretrained: bool = True) -> nn.Module:
    """Build a transfer-learning image classifier with a configurable backbone."""
    if backbone == "mobilenet_v3_small":
        weights = models.MobileNet_V3_Small_Weights.DEFAULT if pretrained else None
        model = models.mobilenet_v3_small(weights=weights)
        in_features = model.classifier[-1].in_features
        model.classifier[-1] = nn.Linear(in_features, num_classes)
        return model

    if backbone == "resnet18":
        weights = models.ResNet18_Weights.DEFAULT if pretrained else None
        model = models.resnet18(weights=weights)
        in_features = model.fc.in_features
        model.fc = nn.Linear(in_features, num_classes)
        return model

    raise ValueError(f"Unsupported backbone '{backbone}'. Supported: {SUPPORTED_BACKBONES}")


def build_train_transform(
    image_size: int, mean: list[float] | None = None, std: list[float] | None = None
):
    return transforms.Compose(
        [
            transforms.RandomResizedCrop(image_size, scale=(0.8, 1.0)),
            transforms.RandomHorizontalFlip(p=0.5),
            transforms.ColorJitter(brightness=0.15, contrast=0.15, saturation=0.15),
            transforms.ToTensor(),
            transforms.Normalize(mean=mean or IMAGENET_MEAN, std=std or IMAGENET_STD),
        ]
    )


def build_eval_transform(
    image_size: int, mean: list[float] | None = None, std: list[float] | None = None
):
    return transforms.Compose(
        [
            transforms.Resize((image_size, image_size)),
            transforms.ToTensor(),
            transforms.Normalize(mean=mean or IMAGENET_MEAN, std=std or IMAGENET_STD),
        ]
    )


def check_image_assessability(
    image: Image.Image,
    min_dimension: int = 64,
    min_luma_std: float = 8.0,
    min_luma_mean: float = 8.0,
    max_luma_mean: float = 248.0,
) -> tuple[bool, str | None]:
    """Screen out severely dark, overexposed, blank, or tiny images before prediction."""
    width, height = image.size
    if width < min_dimension or height < min_dimension:
        return False, f"Image resolution ({width}x{height}) is too low to assess."

    gray = image.convert("L")
    stat = ImageStat.Stat(gray)
    mean_luma = stat.mean[0]
    std_luma = stat.stddev[0]

    if std_luma < min_luma_std:
        return False, "Image lacks visual detail (obscured, blank, or uniform frame)."
    if mean_luma < min_luma_mean:
        return False, "Image is too dark to assess bin condition."
    if mean_luma > max_luma_mean:
        return False, "Image is severely overexposed to assess bin condition."

    return True, None
