"""Trim blank margins from JPEG images while keeping a small border."""

import argparse
from pathlib import Path

from PIL import Image


MIN_CONTENT_PIXELS_PER_COLUMN = 5


def crop_image(image_path: Path, output_path: Path, padding: int, threshold: int) -> bool:
    with Image.open(image_path) as image:
        gray = image.convert("L")
        content_mask = gray.point(lambda value: 255 if value < threshold else 0)
        bounds = content_mask.getbbox()

        if bounds is None:
            print(f"警告: 黒い内容が見つからないためスキップしました: {image_path.name}")
            return False

        left, top, right, bottom = bounds
        mask_data = content_mask.tobytes()
        leftmost_content = next(
            (
                x
                for x in range(image.width)
                if mask_data[x::image.width].count(255) >= MIN_CONTENT_PIXELS_PER_COLUMN
            ),
            left,
        )
        rightmost_content = next(
            (
                x
                for x in range(image.width - 1, -1, -1)
                if mask_data[x::image.width].count(255) >= MIN_CONTENT_PIXELS_PER_COLUMN
            ),
            right - 1,
        )
        left = leftmost_content
        right = rightmost_content + 1
        crop_bounds = (
            max(0, left - padding),
            max(0, top - padding),
            min(image.width, right + padding),
            min(image.height, bottom + padding),
        )
        cropped = image.crop(crop_bounds)
        save_options = {"quality": 95, "optimize": True}
        if "exif" in image.info:
            save_options["exif"] = image.info["exif"]
        cropped.save(output_path, **save_options)

    print(f"{image_path.name}: {crop_bounds[2] - crop_bounds[0]}x{crop_bounds[3] - crop_bounds[1]} に切り取り")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="JPEG画像の白い余白を切り取ります。")
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=Path(__file__).resolve().parent,
        help="入力画像のフォルダ（既定: このスクリプトと同じフォルダ）",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        help="出力フォルダ（既定: 入力フォルダ内のcropped）",
    )
    parser.add_argument("--padding", type=int, default=5, help="内容の周囲に残す余白(px、既定: 5)")
    parser.add_argument(
        "--threshold",
        type=int,
        default=245,
        help="この値より暗い画素を内容として扱う閾値(0-255、既定: 245)",
    )
    args = parser.parse_args()

    input_dir = args.input_dir.resolve()
    output_dir = args.output_dir or input_dir / "cropped"
    output_dir = output_dir.resolve()

    if not input_dir.is_dir():
        parser.error(f"入力フォルダが見つかりません: {input_dir}")
    if output_dir == input_dir:
        parser.error("出力フォルダに入力フォルダ自体は指定できません。")
    if args.padding < 0:
        parser.error("--padding は0以上を指定してください。")
    if not 0 <= args.threshold <= 255:
        parser.error("--threshold は0から255の範囲で指定してください。")

    image_paths = sorted(
        path for path in input_dir.iterdir()
        if path.is_file() and path.suffix.lower() in {".jpg", ".jpeg"}
    )
    if not image_paths:
        parser.error(f"JPEG画像が見つかりません: {input_dir}")

    output_dir.mkdir(parents=True, exist_ok=True)
    succeeded = 0
    failed = 0
    for image_path in image_paths:
        try:
            if crop_image(image_path, output_dir / image_path.name, args.padding, args.threshold):
                succeeded += 1
            else:
                failed += 1
        except (OSError, ValueError) as error:
            print(f"エラー: {image_path.name}: {error}")
            failed += 1

    print(f"完了: {succeeded}枚を保存、{failed}枚をスキップ/失敗しました。出力先: {output_dir}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())