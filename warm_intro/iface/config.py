"""产品配置：文案、字段、样例和主题只在这里改。"""

PRODUCT = {
  "name": "Warm Intro",
  "scope": "local",
  "slug": "warm-intro",
  "pkg": "warm_intro",
  "cn": "引荐台",
  "kicker": "双方同意后的引荐草稿",
  "headline": "两边都点头，再把联系方式递过去。",
  "deck": "成员填想找什么、能提供什么；匹配理由只引用原话，双方同意前联系方式保持私有。",
  "action": "生成引荐草稿",
  "steps": [
    "收成员意向",
    "找共同议题",
    "双方同意后起草"
  ],
  "fields": [
    {
      "name": "members",
      "label": "成员（id,name,offers,needs,contact）",
      "rows": 10
    },
    {
      "name": "consents",
      "label": "同意（pair,side,status）",
      "rows": 8
    }
  ],
  "sample": {
    "members": "id,name,offers,needs,contact\nM1,阿岚,品牌设计,找场地,m1@example.com\nM2,小何,活动场地,找设计,m2@example.com\nM3,老周,摄影,找文案,m3@example.com\nM4,小林,文案,找摄影,m4@example.com\nM5,阿青,插画,找印刷,m5@example.com\nM6,小赵,印刷,找插画,m6@example.com\nM7,阿禾,场地,找设计,m7@example.com\nM8,阿水,翻译,找场地,m8@example.com",
    "consents": "pair,side,status\nM1-M2,M1,yes\nM1-M2,M2,no\nM4-M3,M4,yes\nM4-M3,M3,yes"
  },
  "theme": {
    "bg": "#eef0ef",
    "surface": "#fbfdfb",
    "ink": "#23302a",
    "muted": "#6c7770",
    "line": "#d3ddd7",
    "accent": "#2f6b57",
    "accent2": "#b27635",
    "radius": "10px",
    "font": "system-ui, sans-serif",
    "serif": "Georgia, serif"
  },
  "layout": "split"
}
