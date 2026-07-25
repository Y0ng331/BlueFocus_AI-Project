# -*- coding: utf-8 -*-
"""Keeta竞品素材分析周报 - 外部飞书多维表格缩略图获取

通过 lark-cli 从飞书 Base 表格获取素材缩略图附件的 file_token，
构建 (品牌, 核心方向, 维度字段, 标签值) -> file_token 的索引。
"""

import json
import subprocess
import re


def parse_base_url(url: str) -> dict:
    """从飞书 Base URL 解析 base_token, table_id, view_id。

    支持格式:
        https://xxx.feishu.cn/base/HVXhbYmvhatdAhsmOHkcnRtgnzg?table=tblXXX&view=vewXXX
        https://xxx.feishu.cn/wiki/TOKEN?table=tblXXX&view=vewXXX  (wiki内嵌多维表格)
    """
    result = {}
    # 提取 base_token (路径中 /base/ 后的部分)
    m = re.search(r'/base/([A-Za-z0-9]+)', url)
    if m:
        result['base_token'] = m.group(1)
    else:
        # 支持 wiki 内嵌的多维表格：通过 lark-cli 解析 wiki node 获取 obj_token
        m = re.search(r'/wiki/([A-Za-z0-9]+)', url)
        if m:
            wiki_token = m.group(1)
            obj_token = _resolve_wiki_bitable(wiki_token, url)
            if obj_token:
                result['base_token'] = obj_token

    # 提取 table_id
    m = re.search(r'[?&]table=([A-Za-z0-9]+)', url)
    if m:
        result['table_id'] = m.group(1)
    # 提取 view_id (可选)
    m = re.search(r'[?&]view=([A-Za-z0-9]+)', url)
    if m:
        result['view_id'] = m.group(1)
    return result


def _resolve_wiki_bitable(wiki_token: str, url: str) -> str:
    """通过 lark-cli 解析 wiki node 获取实际的 bitable obj_token。"""
    result = _run_lark_cli([
        'wiki', '+node-get',
        '--node-token', url,
        '--format', 'json',
    ])
    if result.get('ok'):
        data = result.get('data', {})
        if data.get('obj_type') == 'bitable':
            return data.get('obj_token', '')
    return ''


def _run_lark_cli(args: list, timeout: int = 60) -> dict:
    """执行 lark-cli 命令并返回 JSON 结果。"""
    import shutil
    lark_cli = shutil.which('lark-cli') or 'lark-cli.cmd'
    cmd = [lark_cli] + args
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, encoding='utf-8'
        )
        output = proc.stdout.strip() or proc.stderr.strip()
        return json.loads(output)
    except (subprocess.TimeoutExpired, json.JSONDecodeError, FileNotFoundError) as e:
        print(f"    [thumbnail_fetcher] lark-cli 调用失败: {e}")
        return {"ok": False}


def fetch_base_records(base_token: str, table_id: str, view_id: str = None) -> list:
    """从飞书 Base 获取所有记录（含缩略图附件）。

    Returns:
        list of records, each record is a list of field values in order:
        [品牌, 核心方向, 食物品类, 合作商家, 选品策略, 钩子, 出镜人数, 人设, 场景, 脚本结构, 利益点, 玩法类型, 素材缩略图, 曝光数]
    """
    field_names = [
        "品牌", "核心方向", "食物品类", "合作商家", "选品策略",
        "钩子", "出镜人数", "人设", "场景", "脚本结构",
        "利益点", "玩法类型", "素材缩略图", "曝光数"
    ]

    all_records = []
    offset = 0
    page_size = 200

    while True:
        args = [
            'base', '+record-list',
            '--base-token', base_token,
            '--table-id', table_id,
            '--format', 'json',
            '--limit', str(page_size),
            '--offset', str(offset),
            '--as', 'user',
        ]
        # 添加字段筛选
        for fn in field_names:
            args.extend(['--field-id', fn])
        # 如果有 view_id，用它来预筛选
        if view_id:
            args.extend(['--view-id', view_id])

        result = _run_lark_cli(args)
        if not result.get('ok'):
            print(f"    [thumbnail_fetcher] 获取记录失败 (offset={offset})")
            break

        data = result.get('data', {})
        records = data.get('data', [])
        all_records.extend(records)

        if not data.get('has_more', False):
            break
        offset += page_size

    return all_records


def build_thumbnail_index(records: list) -> dict:
    """构建缩略图索引。

    索引结构: {
        "品牌|核心方向|维度字段名|标签值": file_token
    }

    对于同一个 key，保留曝光数最高的记录的缩略图。
    """
    # 字段位置映射 (对应 fetch_base_records 的 field_names 顺序)
    DIM_MAP = {
        '食物品类': 2,
        '合作商家': 3,
        '选品策略': 4,
        '钩子': 5,
        '出镜人数': 6,
        '人设': 7,
        '场景': 8,
        '脚本结构': 9,
        '利益点': 10,
        '玩法类型': 11,
    }

    index = {}  # key -> (impression, file_token)

    for rec in records:
        if not rec or len(rec) < 14:
            continue
        brand = rec[0]
        core_dir = rec[1]
        attachments = rec[12]
        impression = rec[13] or 0

        if not attachments or not isinstance(attachments, list) or len(attachments) == 0:
            continue
        file_token = attachments[0].get('file_token') if isinstance(attachments[0], dict) else None
        if not file_token:
            continue

        for dim_name, idx in DIM_MAP.items():
            tag_val = rec[idx]
            if not tag_val or tag_val == 'NA':
                continue
            key = f"{brand}|{core_dir}|{dim_name}|{tag_val}"
            if key not in index or impression > index[key][0]:
                index[key] = (impression, file_token)

    # 简化为 key -> file_token
    return {k: v[1] for k, v in index.items()}


def lookup_thumbnail(index: dict, brand: str, core_dir: str, dim_field: str, tag_val: str) -> str:
    """在索引中查找缩略图 file_token。

    Returns:
        file_token 字符串，未找到返回空字符串。
    """
    if not tag_val or tag_val == 'NA':
        return ''
    key = f"{brand}|{core_dir}|{dim_field}|{tag_val}"
    token = index.get(key, '')
    if not token:
        # 回退：不限核心方向，只按品牌+维度+标签匹配
        for k, v in index.items():
            parts = k.split('|')
            if parts[0] == brand and parts[2] == dim_field and parts[3] == tag_val:
                return v
    return token


def fetch_and_build_index(base_url: str) -> dict:
    """一站式：解析 URL → 获取记录 → 构建索引。

    Args:
        base_url: 飞书多维表格 URL

    Returns:
        缩略图索引 dict，key 格式为 "品牌|核心方向|维度字段|标签值"
    """
    params = parse_base_url(base_url)
    if 'base_token' not in params or 'table_id' not in params:
        print(f"    [thumbnail_fetcher] URL 解析失败: {base_url}")
        return {}

    print(f"    [thumbnail_fetcher] 获取 Base 数据: {params['base_token']}/{params['table_id']}")
    records = fetch_base_records(
        params['base_token'],
        params['table_id'],
        params.get('view_id')
    )
    print(f"    [thumbnail_fetcher] 获取到 {len(records)} 条记录")

    if not records:
        return {}

    index = build_thumbnail_index(records)
    print(f"    [thumbnail_fetcher] 索引构建完成，共 {len(index)} 个映射")
    return index
