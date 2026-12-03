"""产品配置：文案、字段、样例和主题只在这里改。"""

PRODUCT = {
    "name": "Warm Intro",
    "scope": "local",
    "slug": "warm-intro",
    "pkg": "warm_intro",
    "cn": "引荐台",
    "version": "0.1.12",
    "kicker": "双方同意后的引荐草稿",
    "headline": "两边都点头，再把联系方式递过去。",
    "deck": "成员填想找什么、能提供什么；配对理由只引用双方原话，双方同意前联系方式只显示掩码。",
    "action": "打开引荐工作台",
    "steps": ["收成员意向", "找共同议题", "双方同意后起草"],
    "fields": [
        {"name": "members", "label": "成员（id,name,offers,needs,contact）", "rows": 10},
        {"name": "consents", "label": "同意（pair,side,status）", "rows": 8},
    ],
    "sample": {
        "members": "id,name,offers,needs,contact\nM1,阿岚,品牌设计,找场地,m1@example.com\nM2,小何,活动场地,找设计,m2@example.com\nM3,老周,摄影,找文案,m3@example.com\nM4,小林,文案,找摄影,m4@example.com\nM5,阿青,插画,找印刷,m5@example.com\nM6,小赵,印刷,找插画,m6@example.com",
        "consents": "pair,side,status\nM1-M2,M1,yes\nM1-M2,M2,no\nM4-M3,M4,yes\nM4-M3,M3,yes",
    },
    "theme": {
        "bg": "#f0eee7",
        "surface": "#fffdf8",
        "ink": "#1f2a24",
        "muted": "#6f756c",
        "line": "#d8d2c2",
        "accent": "#2f5d4a",
        "accent2": "#b5663b",
        "radius": "8px",
        "font": "system-ui, -apple-system, Segoe UI, sans-serif",
        "serif": "Georgia, Songti SC, STSong, SimSun, serif",
    },
    "layout": "desk",
}
