// Fetch all records from Feishu Base and convert to CSV
const { execSync } = require('child_process');
const fs = require('fs');
const path = require('path');

const BASE_TOKEN = 'PhNrbjZlBas8W7sy9VwcsULPnxb';
const TABLE_ID = 'tbl0AHJyBNv5Y3lb';
const VIEW_ID = 'vewidNnzCb';

// CSV columns needed by the skill
const CSV_HEADERS = [
    '品牌', '素材url', '素材缩略图', '素材类型', '渠道', '曝光数',
    '上线时间', '素材时长', '投放天数', '核心方向', '利益点', '选品策略',
    '合作商家', '食物品类', '场景', '玩法类型', '出镜人数', '脚本结构',
    '钩子', '人设', '面向人群', '中文标题', '中文文案', '原始字段-打标结果', '原始字段-数据'
];

// Field positions in the raw record array (after record_id at pos 0)
const FIELD_MAP = {
    '品牌': 1,
    '素材url': 2,
    '素材缩略图': 3,  // attachment array
    '素材类型': 4,     // array like ["vid"]
    '渠道': 5,
    // CTA at pos 6 - skip
    '曝光数': 7,
    '上线时间': 8,
    '素材时长': 9,
    '投放天数': 10,
    '核心方向': 11,
    '利益点': 12,
    '选品策略': 13,
    '合作商家': 14,
    '食物品类': 15,
    '场景': 16,
    '玩法类型': 17,
    '出镜人数': 18,
    '脚本结构': 19,
    '钩子': 20,
    '人设': 21,
    '面向人群': 22,
    '中文标题': 23,
    '中文文案': 24,
    '原始字段-打标结果': 25,
    '原始字段-数据': 26,
};

function fetchPage(offset) {
    const cmd = [
        'lark-cli', 'base', '+record-list',
        '--base-token', BASE_TOKEN,
        '--table-id', TABLE_ID,
        '--view-id', VIEW_ID,
        '--limit', '200',
        '--offset', String(offset),
        '--format', 'json',
        '--as', 'user'
    ].join(' ');

    try {
        const output = execSync(cmd, { encoding: 'utf-8', timeout: 60000 });
        return JSON.parse(output);
    } catch (e) {
        console.error(`Error fetching offset ${offset}:`, e.message);
        return { ok: false };
    }
}

function extractField(record, fieldName) {
    const pos = FIELD_MAP[fieldName];
    if (pos === undefined || pos >= record.length) return '';

    let val = record[pos];

    // Handle special field types
    if (fieldName === '素材缩略图') {
        // Attachment array -> extract first file's name (URL)
        if (Array.isArray(val) && val.length > 0 && val[0].name) {
            return val[0].name;
        }
        return '';
    }
    if (fieldName === '素材类型') {
        // Array like ["vid"] -> extract first element
        if (Array.isArray(val) && val.length > 0) return val[0];
        return '';
    }
    if (fieldName === '素材url') {
        // Markdown link format -> extract URL
        if (typeof val === 'string') {
            const m = val.match(/\[([^\]]+)\]/);
            if (m) return m[1];
        }
        return val || '';
    }

    if (val === null || val === undefined) return '';
    return String(val);
}

function escapeCsv(val) {
    const s = String(val);
    if (s.includes(',') || s.includes('"') || s.includes('\n') || s.includes('\r')) {
        return '"' + s.replace(/"/g, '""') + '"';
    }
    return s;
}

// Main
console.log('Fetching records from Feishu Base...');
let allRecords = [];
let offset = 0;

while (true) {
    console.log(`  Fetching offset ${offset}...`);
    const result = fetchPage(offset);
    if (!result.ok) {
        console.error('  Failed to fetch, stopping.');
        break;
    }
    const records = result.data.data || [];
    allRecords = allRecords.concat(records);
    console.log(`  Got ${records.length} records (total: ${allRecords.length})`);

    if (!result.data.has_more) break;
    offset += 200;
}

console.log(`\nTotal records: ${allRecords.length}`);

// Convert to CSV
const csvLines = [CSV_HEADERS.map(escapeCsv).join(',')];

for (const rec of allRecords) {
    const row = CSV_HEADERS.map(h => escapeCsv(extractField(rec, h)));
    csvLines.push(row.join(','));
}

const csvPath = path.join(__dirname, 'data.csv');
fs.writeFileSync(csvPath, '\ufeff' + csvLines.join('\n'), 'utf-8');
console.log(`\nCSV saved to: ${csvPath}`);
console.log(`Rows: ${allRecords.length}`);
