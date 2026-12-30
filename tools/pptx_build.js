// PPTX 组装器：读取 export_pptx.py 产出的页面清单 JSON，生成 .pptx
// 用法： node tools/pptx_build.js <manifest.json>
// manifest 结构：
// {
//   "out": "输出路径.pptx",
//   "title": "标题", "subtitle": "副标题",
//   "meta": { "school":"", "term":"", "minutes":"", "seed":"", "tplLabel":"", "total":0, "mode":"", "modeLabel":"" },
//   "slides": [ { "kind":"cover" }, { "kind":"section", "title":"..." },
//               { "kind":"image", "img":"相对路径.png", "caption":"", "notes":"", "title":"" },
//               { "kind":"answers", "rows":[["1","答案"],...] },
//               { "kind":"ending" } ]
// }
const fs = require('fs');
const path = require('path');
const PptxGenJS = require('./node_modules/pptxgenjs');

const manifestPath = process.argv[2];
if (!manifestPath) {
  console.error('用法: node tools/pptx_build.js <manifest.json>');
  process.exit(1);
}
const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
const baseDir = path.dirname(path.resolve(manifestPath));
const meta = manifest.meta || {};

const C = {
  ink: '1C2430',
  sub: '5B6B7F',
  line: 'D8E0EA',
  brand: '1D4ED8',
  band: 'EEF3FB',
  paper: 'FFFFFF',
  warn: 'B45309',
};

const FONT = '微软雅黑';
const FONT_EN = 'Calibri';

function addTitleBar(slide, text, sub) {
  slide.addShape('rect', { x: 0, y: 0, w: 13.333, h: 0.72, fill: { color: C.band }, line: { color: C.band } });
  slide.addShape('rect', { x: 0, y: 0, w: 0.14, h: 0.72, fill: { color: C.brand }, line: { color: C.brand } });
  slide.addText(text || '', {
    x: 0.42, y: 0.02, w: 9.4, h: 0.68, fontSize: 21, bold: true, color: C.ink,
    fontFace: FONT, align: 'left', valign: 'middle',
  });
  if (sub) {
    slide.addText(sub, {
      x: 9.9, y: 0.02, w: 3.1, h: 0.68, fontSize: 11.5, color: C.sub,
      fontFace: FONT, align: 'right', valign: 'middle',
    });
  }
}

function addFooter(slide, idx, total) {
  slide.addShape('line', { x: 0.5, y: 7.0, w: 12.33, h: 0, line: { color: C.line, width: 0.75 } });
  const left = [meta.school, meta.term, meta.tplLabel].filter(Boolean).join('  ·  ');
  if (left) {
    slide.addText(left, {
      x: 0.5, y: 7.02, w: 8.6, h: 0.34, fontSize: 9.5, color: C.sub,
      fontFace: FONT, align: 'left', valign: 'middle',
    });
  }
  slide.addText(String(idx + 1) + ' / ' + total, {
    x: 10.6, y: 7.02, w: 2.23, h: 0.34, fontSize: 9.5, color: C.sub,
    fontFace: FONT, align: 'right', valign: 'middle',
  });
}

function main() {
  const pptx = new PptxGenJS();
  pptx.defineLayout({ name: 'WT169', width: 13.333, height: 7.5 });
  pptx.layout = 'WT169';
  pptx.author = meta.school || '优题库';
  pptx.company = meta.school || '';
  pptx.title = manifest.title || '优题库组卷';
  pptx.subject = meta.modeLabel || '';

  const slides = manifest.slides || [];
  slides.forEach((sl, i) => {
    const s = pptx.addSlide();
    s.background = { color: C.paper };

    if (sl.kind === 'cover') {
      // 封面：原生可编辑文字
      s.addShape('rect', { x: 0, y: 0, w: 13.333, h: 7.5, fill: { color: 'F7FAFF' }, line: { color: 'F7FAFF' } });
      s.addShape('rect', { x: 0, y: 0, w: 0.26, h: 7.5, fill: { color: C.brand }, line: { color: C.brand } });
      s.addText(meta.school || '', {
        x: 1.1, y: 1.15, w: 11.2, h: 0.5, fontSize: 17, color: C.sub, fontFace: FONT, charSpacing: 3,
      });
      s.addText(manifest.title || '', {
        x: 1.05, y: 1.78, w: 11.4, h: 1.5, fontSize: 42, bold: true, color: C.ink, fontFace: FONT, lineSpacingMultiple: 1.15,
      });
      if (manifest.subtitle) {
        s.addText(manifest.subtitle, {
          x: 1.1, y: 3.25, w: 11.2, h: 0.6, fontSize: 16, color: C.sub, fontFace: FONT,
        });
      }
      const bits = [];
      if (meta.modeLabel) bits.push(meta.modeLabel);
      if (meta.total) bits.push('满分 ' + meta.total + ' 分');
      if (meta.minutes) bits.push('时长 ' + meta.minutes + ' 分钟');
      if (meta.chapter) bits.push(meta.chapter);
      if (meta.knowledge) bits.push(meta.knowledge);
      if (meta.seed) bits.push('种子 ' + meta.seed);
      s.addText(bits.join('   ·   '), {
        x: 1.1, y: 4.05, w: 11.2, h: 0.5, fontSize: 13, color: C.brand, fontFace: FONT,
      });
      s.addShape('line', { x: 1.1, y: 4.75, w: 4.2, h: 0, line: { color: C.line, width: 1.25 } });
      if (sl.note) {
        s.addText(sl.note, {
          x: 1.1, y: 5.0, w: 11.2, h: 1.1, fontSize: 12, color: C.sub, fontFace: FONT, lineSpacingMultiple: 1.4,
        });
      }
      s.addText(meta.term || '', {
        x: 1.1, y: 6.35, w: 11.2, h: 0.45, fontSize: 12, color: C.sub, fontFace: FONT,
      });
      return;
    }

    if (sl.kind === 'section') {
      s.addShape('rect', { x: 0, y: 0, w: 13.333, h: 7.5, fill: { color: 'F5F8FD' }, line: { color: 'F5F8FD' } });
      s.addText(sl.title || '', {
        x: 1.1, y: 2.7, w: 11.2, h: 1.1, fontSize: 34, bold: true, color: C.ink, fontFace: FONT, align: 'center',
      });
      if (sl.subtitle) {
        s.addText(sl.subtitle, {
          x: 1.1, y: 3.85, w: 11.2, h: 0.6, fontSize: 15, color: C.sub, fontFace: FONT, align: 'center',
        });
      }
      s.addShape('rect', { x: 6.07, y: 4.55, w: 1.2, h: 0.045, fill: { color: C.brand }, line: { color: C.brand } });
      return;
    }

    if (sl.kind === 'image') {
      const img = path.resolve(baseDir, sl.img);
      if (sl.title) addTitleBar(s, sl.title, sl.headSub);
      // 图片按页内可用区域等比缩放居中
      const top = sl.title ? 0.92 : 0.35;
      const availH = 7.0 - top - 0.42;
      const availW = 12.53;
      s.addImage({ path: img, x: 0.4, y: top, w: availW, h: availH, sizing: { type: 'contain', w: availW, h: availH } });
      if (sl.notes) s.addNotes([String(sl.notes)]);
      addFooter(s, i, slides.length);
      return;
    }

    if (sl.kind === 'answers') {
      addTitleBar(s, sl.title || '答案速查', sl.headSub);
      const rows = (sl.rows || []).map((r) => [
        { text: r[0], options: { bold: true, color: C.brand } },
        { text: r[1], options: { color: C.ink } },
      ]);
      s.addTable(rows, {
        x: 0.55, y: 1.05, w: 12.2, colW: [1.0, 11.2],
        border: { type: 'solid', color: C.line, pt: 0.75 },
        fontSize: 13, fontFace: FONT, color: C.ink, valign: 'middle',
        rowH: 0.42, margin: [4, 8, 4, 8], autoPage: false,
      });
      if (sl.notes) s.addNotes([String(sl.notes)]);
      addFooter(s, i, slides.length);
      return;
    }

    if (sl.kind === 'ending') {
      s.addShape('rect', { x: 0, y: 0, w: 13.333, h: 7.5, fill: { color: 'F5F8FD' }, line: { color: 'F5F8FD' } });
      s.addText(sl.title || '讲完了', {
        x: 1.1, y: 2.9, w: 11.2, h: 1.0, fontSize: 34, bold: true, color: C.ink, fontFace: FONT, align: 'center',
      });
      if (sl.subtitle) {
        s.addText(sl.subtitle, {
          x: 1.1, y: 3.95, w: 11.2, h: 0.6, fontSize: 14, color: C.sub, fontFace: FONT, align: 'center',
        });
      }
      return;
    }
  });

  const out = path.resolve(baseDir, manifest.out || 'out.pptx');
  return pptx.writeFile({ fileName: out }).then(() => {
    console.log('PPTX 已生成: ' + out);
    console.log('幻灯片数: ' + slides.length);
  });
}

main().catch((e) => {
  console.error('生成失败: ' + (e && e.stack ? e.stack : e));
  process.exit(1);
});
