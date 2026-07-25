#!/usr/bin/env python3
"""
asset_collector.py -- Blueprint asset extraction and per-scene asset collection.

Pure extraction logic with no side effects beyond logging.
"""

from state_manager import log


# ── Asset Extraction ─────────────────────────────────────────────────────────

def extract_assets_from_blueprint(blueprint_data: dict) -> dict:
    """从蓝图中提取所有参考资产 URL"""
    bp = blueprint_data.get("blueprint", blueprint_data)

    assets = {
        "product_name": bp.get("product", {}).get("name", ""),
        "product_images": [],
        "character_images": {},
        "scene_images": {},
        "voice_audios": {},
        "prop_images": {},
        "brand_asset_images": {},
        "screenshot_images": {},
        "sticker_images": {},
    }

    # Read product images from assets.product_images (new format)
    bp_assets = bp.get("assets", {})
    for pimg in bp_assets.get("product_images", []):
        url = pimg.get("reference_image", "")
        name = pimg.get("name", "")
        if url:
            assets["product_images"].append({
                "url": url,
                "name": name,
                "type": pimg.get("type", ""),
                "description": pimg.get("description", ""),
                "source": pimg.get("source", ""),
            })
    # Fallback: read from product.images (legacy format)
    if not assets["product_images"]:
        for img in bp.get("product", {}).get("images", []):
            url = img.get("url", "")
            if url:
                assets["product_images"].append({
                    "url": url, "name": "", "type": "", "description": "", "source": "",
                })

    # Read assets from blueprint.assets layer
    bp_assets = bp.get("assets", {})
    bp_characters = bp_assets.get("characters", [])
    bp_scenes = bp_assets.get("scenes", [])
    bp_voices = bp_assets.get("voices", [])

    for char in bp_characters:
        name = char.get("name", "")
        ref_img = char.get("reference_image", "")
        if name and ref_img:
            assets["character_images"][name] = ref_img

    for scene in bp_scenes:
        name = scene.get("name", "")
        ref_img = scene.get("reference_image", "")
        if name and ref_img:
            assets["scene_images"][name] = ref_img

    for voice in bp_voices:
        char_name = voice.get("character", "")
        ref_audio = voice.get("reference_audio", "")
        if char_name and ref_audio:
            assets["voice_audios"][char_name] = ref_audio

    # Extended asset categories
    for prop in bp_assets.get("props", []):
        name = prop.get("name", "")
        ref_img = prop.get("reference_image", "")
        if name and ref_img:
            assets["prop_images"][name] = ref_img

    for ba in bp_assets.get("brand_assets", []):
        name = ba.get("name", "")
        ref_img = ba.get("reference_image", "")
        if name and ref_img:
            assets["brand_asset_images"][name] = ref_img

    for ss in bp_assets.get("screenshots", []):
        name = ss.get("name", "")
        ref_img = ss.get("reference_image", "")
        if name and ref_img:
            assets["screenshot_images"][name] = ref_img

    for st in bp_assets.get("stickers", []):
        name = st.get("name", "")
        ref_img = st.get("reference_image", "")
        if name and ref_img:
            assets["sticker_images"][name] = ref_img

    return assets


def collect_scene_assets(scene: dict, assets: dict):
    """为单个 scene 收集参考资产，返回 (image_urls, audio_urls, asset_descriptions, reference_assets)

    reference_assets: list of {type, name, url} for detailed tracking in result file.

    产品图仅在 scene 的 props 或 shots 的 action/dialogue 中提及产品名时才加入。
    """
    image_urls = []
    audio_urls = []
    asset_desc = []
    reference_assets = []  # detailed asset info for result file

    # ── 判断本 scene 是否涉及产品 ──
    product_name = assets.get("product_name", "")
    scene_mentions_product = False
    if product_name:
        # 检查 props
        props = scene.get("props", [])
        for prop in props:
            if isinstance(prop, str) and product_name in prop:
                scene_mentions_product = True
                break

        # 检查 shots 的 action 和 dialogue
        if not scene_mentions_product:
            for shot in scene.get("shots", []):
                action = shot.get("action", "")
                dialogue = shot.get("audio", {}).get("dialogue", "")
                if product_name in action or product_name in dialogue:
                    scene_mentions_product = True
                    break

    # 1. 场景参考图
    location_name = scene.get("location", {}).get("name", "")
    if location_name and location_name in assets["scene_images"]:
        url = assets["scene_images"][location_name]
        image_urls.append(url)
        asset_desc.append(f"图片{len(image_urls)}: 场景「{location_name}」的参考图")
        reference_assets.append({"type": "image", "category": "scene", "name": location_name, "url": url})

    # 2. 产品图（仅在本 scene 涉及产品时才加入，全部传入让 LLM 自行选择）
    if scene_mentions_product:
        for i, pimg in enumerate(assets["product_images"]):
            url = pimg["url"] if isinstance(pimg, dict) else pimg
            pname = (pimg.get("name", "") if isinstance(pimg, dict) else "") or f"产品图_{i+1}"
            ptype = pimg.get("type", "") if isinstance(pimg, dict) else ""
            pdesc = pimg.get("description", "") if isinstance(pimg, dict) else ""
            # 构建完整描述：名称 + 类别 + 内容描述
            parts = [pname]
            if ptype:
                parts.append(f"类别: {ptype}")
            if pdesc:
                parts.append(f"内容: {pdesc}")
            label = "，".join(parts) + f"（产品「{product_name}」）"
            image_urls.append(url)
            asset_desc.append(f"图片{len(image_urls)}: {label}")
            reference_assets.append({"type": "image", "category": "product", "name": pname, "url": url})

    # 3. 角色参考图（按出场顺序）
    for char in scene.get("characters", []):
        char_name = char.get("name", "")
        if char_name and char_name in assets["character_images"]:
            url = assets["character_images"][char_name]
            image_urls.append(url)
            asset_desc.append(f"图片{len(image_urls)}: 角色「{char_name}」的参考图")
            reference_assets.append({"type": "image", "category": "character", "name": char_name, "url": url})

    # 4. 道具/品牌素材/截图/贴纸参考图
    # Scan scene.props and all shots' action/dialogue/visual_elements for asset name mentions
    EXTRA_ASSET_CATEGORIES = [
        ("prop_images", "prop", "道具"),
        ("brand_asset_images", "brand_asset", "品牌素材"),
        ("screenshot_images", "screenshot", "截图"),
        ("sticker_images", "sticker", "贴纸"),
    ]
    # Collect all text from scene props + shots for matching
    scene_text_parts = []
    for prop in scene.get("props", []):
        if isinstance(prop, str):
            scene_text_parts.append(prop)
        elif isinstance(prop, dict):
            scene_text_parts.append(prop.get("name", ""))
    for shot in scene.get("shots", []):
        scene_text_parts.append(shot.get("action", ""))
        scene_text_parts.append(shot.get("audio", {}).get("dialogue", ""))
        ve = shot.get("visual_elements", {})
        if isinstance(ve, dict):
            # 扫描 visual_elements 中所有字符串值
            for v in ve.values():
                if isinstance(v, str):
                    scene_text_parts.append(v)
        elif isinstance(ve, str):
            scene_text_parts.append(ve)
    scene_full_text = " ".join(scene_text_parts)

    added_extra = set()  # avoid duplicates
    for asset_key, category, label in EXTRA_ASSET_CATEGORIES:
        for name, url in assets.get(asset_key, {}).items():
            if name in added_extra:
                continue
            # Check if this asset name appears in scene props or shots
            if name in scene_full_text:
                image_urls.append(url)
                asset_desc.append(f"图片{len(image_urls)}: {label}「{name}」的参考图")
                reference_assets.append({"type": "image", "category": category, "name": name, "url": url})
                added_extra.add(name)

    # 5. 语音参考音频（从蓝图 voices 中所有 character name 匹配 dialogue，不依赖 scene.characters）
    scene_voices_with_dialogue = set()
    for shot in scene.get("shots", []):
        dialogue = shot.get("audio", {}).get("dialogue", "")
        if dialogue:
            for voice_char_name in assets.get("voice_audios", {}).keys():
                if voice_char_name in dialogue:
                    scene_voices_with_dialogue.add(voice_char_name)

    for char_name in scene_voices_with_dialogue:
        url = assets["voice_audios"][char_name]
        audio_urls.append(url)
        asset_desc.append(f"音频{len(audio_urls)}: 角色「{char_name}」的参考音色")
        reference_assets.append({"type": "audio", "category": "voice", "name": char_name, "url": url})

    return image_urls, audio_urls, asset_desc, reference_assets
