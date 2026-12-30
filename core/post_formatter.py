"""
core/post_formatter.py
======================
yagibrary (Astro) 向けフォーマット整形処理、Frontmatter 生成、
過去記事インデックス・内部リンク生成、Evaluator-Optimizer 推敲レポート付加
"""

import os
import re
import yaml
from datetime import datetime, timezone, timedelta
from typing import List, Dict, Any, Optional
from config import DEFAULT_YAGIBRARY_POSTS_DIR
from core.figure_extractor import embed_figures_in_markdown


# yagibrary 側の正規40タグ（タグの無限増殖・表記ゆれを防止）
CANONICAL_TAGS = [
    "物理学", "数理物理", "超弦理論", "場の量子論", "AdS-CFT", "共形場理論",
    "超対称性", "微分幾何学", "量子情報", "量子重力",
    "統計・回帰分析", "因果推論",
    "AI・LLM", "AIエージェント",
    "AWS", "インフラ", "クラウド",
    "セキュリティ", "Webセキュリティ", "Web開発", "Python",
    "アーキテクチャ", "エンジニアリング", "ソフトウェア設計", "DSL", "プログラミング",
    "ビジネス", "マネジメント", "キャリア", "起業", "生産性", "意思決定",
    "資産形成", "キャッシュフロー・クワドラント",
    "読書論考", "古典・歴史", "教養", "健康", "週4時間だけ働く", "動画解説",
]

TAG_ALIASES = {
    "数理物理学": "数理物理",
    "微分幾何": "微分幾何学",
    "素粒子論": "超弦理論",
    "M理論": "超弦理論",
    "F理論": "超弦理論",
    "Dブレーン": "超弦理論",
    "ゲージ理論": "場の量子論",
    "有効場の理論": "場の量子論",
    "トポロジカル場論": "場の量子論",
    "TQFT": "場の量子論",
    "双対性": "場の量子論",
    "超対称共形場理論": "共形場理論",
    "超共形場理論": "共形場理論",
    "カイラル代数": "共形場理論",
    "ホログラフィ": "AdS-CFT",
    "計量経済学": "統計・回帰分析",
    "統計学": "統計・回帰分析",
    "回帰不連続デザイン": "統計・回帰分析",
    "ノンパラメトリック回帰": "統計・回帰分析",
    "AI": "AI・LLM",
    "LLM": "AI・LLM",
    "LLMOps": "AI・LLM",
    "生成AI": "AI・LLM",
    "ループエンジニアリング": "AIエージェント",
    "AWS入門": "AWS",
    "SAA": "AWS",
    "Webアプリケーションセキュリティ": "Webセキュリティ",
    "ウェブセキュリティ": "Webセキュリティ",
    "脆弱性": "Webセキュリティ",
    "脆弱性診断": "Webセキュリティ",
    "セキュアプログラミング": "Webセキュリティ",
    "セキュアコーディング": "Webセキュリティ",
    "Flask": "Python",
    "ソフトウェアアーキテクチャ": "アーキテクチャ",
    "システム設計": "アーキテクチャ",
    "システム開発": "エンジニアリング",
    "デザインパターン": "ソフトウェア設計",
    "設計パターン": "ソフトウェア設計",
    "ドメイン特化言語": "DSL",
    "Martin Fowler": "DSL",
    "構文解析": "DSL",
    "プログラミング言語": "プログラミング",
    "組織論": "マネジメント",
    "組織マネジメント": "マネジメント",
    "リーダーシップ": "マネジメント",
    "キャリア戦略": "キャリア",
    "キャリア論": "キャリア",
    "スタートアップ": "起業",
    "マイクロ起業": "起業",
    "小さくはじめよう": "起業",
    "生産工学": "生産性",
    "心理学": "意思決定",
    "人間心理": "意思決定",
    "ファイナンス": "資産形成",
    "キャッシュフロー": "資産形成",
    "文献解説": "読書論考",
    "書評": "読書論考",
    "古典": "古典・歴史",
    "歴史": "古典・歴史",
    "オデュッセイア": "古典・歴史",
    "ホメロス": "古典・歴史",
    "栄養学": "健康",
    "フォーエバー・ストロング": "健康",
    "YouTube解説": "動画解説",
    "動画要約": "動画解説",
}

_CANONICAL_SET = set(CANONICAL_TAGS)


def normalize_tags(raw_tags: List[Any], genre: str = "general", max_tags: int = 5) -> List[str]:
    """タグを yagibrary の正規40タグに正規化・制限する"""
    result: List[str] = []
    for t in raw_tags or []:
        t_clean = str(t).strip().replace('/', '-').replace('\\', '-').replace(':', '-')
        if not t_clean:
            continue
        mapped = t_clean if t_clean in _CANONICAL_SET else TAG_ALIASES.get(t_clean)
        if mapped and mapped in _CANONICAL_SET and mapped not in result:
            result.append(mapped)
        if len(result) >= max_tags:
            break

    if not result:
        if genre in ["physics", "math"]:
            result = ["物理学", "数理物理"]
        elif genre in ["stats"]:
            result = ["統計・回帰分析", "因果推論"]
        elif genre in ["tech", "engineering"]:
            result = ["エンジニアリング", "アーキテクチャ"]
        elif genre in ["business", "management"]:
            result = ["ビジネス", "マネジメント"]
        elif genre in ["classics", "history", "humanities"]:
            result = ["古典・歴史", "教養"]
        else:
            result = ["読書論考", "教養"]

    return result


def get_existing_arxiv_ids(posts_dir: str) -> set:
    """
    保存先ディレクトリ内の既存記事から、既に執筆済みの arXiv ID を収集。
    """
    existing_ids = set()
    if not os.path.exists(posts_dir):
        return existing_ids

    for fname in os.listdir(posts_dir):
        if not fname.endswith(".md"):
            continue

        m = re.search(r"arxiv-([a-zA-Z0-9_\-]+)\.md$", fname)
        if m:
            clean_id = m.group(1).lower()
            existing_ids.add(clean_id)
            base_clean = re.sub(r"v\d+$", "", clean_id)
            existing_ids.add(base_clean)
            existing_ids.add(clean_id.replace('-', '.'))
            existing_ids.add(base_clean.replace('-', '.'))

        filepath = os.path.join(posts_dir, fname)
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                header = "".join([f.readline() for _ in range(70)])
                found = re.findall(r"arxiv(?:\.org/(?:abs|pdf)/|:?\s*)([0-9]{4}\.[0-9]{4,5}(?:v\d+)?)", header, re.IGNORECASE)
                for fid in found:
                    fid_clean = fid.lower().replace('/', '_').replace('.', '-')
                    existing_ids.add(fid.lower())
                    existing_ids.add(fid_clean)
                    existing_ids.add(re.sub(r"v\d+$", "", fid.lower()))
                    existing_ids.add(re.sub(r"v\d+$", "", fid_clean))
        except Exception:
            pass

    return existing_ids


def is_paper_already_blogged(paper: Dict[str, Any], existing_ids: set) -> bool:
    """論文が既に記事化されているかチェック"""
    raw_id = paper.get("arxiv_id", "").lower()
    clean_id = raw_id.replace('/', '_').replace('.', '-')
    base_id = re.sub(r"v\d+$", "", raw_id)
    base_clean = re.sub(r"v\d+$", "", clean_id)

    candidates = {raw_id, clean_id, base_id, base_clean}
    return any(c in existing_ids for c in candidates)


def load_existing_posts_index(posts_dir: Optional[str] = None) -> List[Dict[str, Any]]:
    """保存先ディレクトリ内の既存記事からインデックスを構築"""
    if posts_dir is None:
        posts_dir = DEFAULT_YAGIBRARY_POSTS_DIR

    index = []
    if not os.path.exists(posts_dir):
        return index

    for fname in os.listdir(posts_dir):
        if not fname.endswith(".md"):
            continue
        slug = fname[:-3]
        filepath = os.path.join(posts_dir, fname)
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                content = f.read()
            m = re.match(r"^---\s*\n(.*?)\n---", content, re.DOTALL)
            if m:
                meta = yaml.safe_load(m.group(1)) or {}
                title = meta.get("title")
                summary = meta.get("summary", "")
                tags = meta.get("tags", [])
                if title:
                    index.append({
                        "slug": slug,
                        "title": title,
                        "summary": summary,
                        "tags": tags if isinstance(tags, list) else [],
                        "url": f"/posts/{slug}/",
                    })
        except Exception:
            continue
    return index


def find_relevant_past_posts(
    current_title: str,
    current_tags: List[str],
    current_text: str,
    posts_index: List[Dict[str, Any]],
    current_slug: Optional[str] = None,
    max_matches: int = 3,
) -> List[Dict[str, Any]]:
    """現在の記事から関連度の高い過去記事を選出"""
    if not posts_index:
        return []

    scored_posts = []
    current_tag_set = {str(t).lower() for t in current_tags}

    arxiv_id_match = re.search(r"(\d{4}[\.-]\d{4,5})", current_title + " " + (current_slug or ""))
    current_arxiv_core = arxiv_id_match.group(1).replace(".", "-") if arxiv_id_match else None

    stopwords = {
        "the", "and", "for", "with", "this", "that", "from", "into", "over", "under", "about",
        "解説", "入門", "理論", "物理学", "記事", "概要", "まとめ", "徹底", "考察",
        "2024", "2025", "2026", "01", "02", "03", "04", "05", "06", "07", "08", "09", "10", "11", "12",
        "part", "vol", "chapter", "第1章", "第2章", "前編", "後編"
    }

    current_keywords = {
        w for w in re.findall(r"[\w]+", (current_title + " " + current_text[:1000]).lower())
        if len(w) >= 2 and w not in stopwords
    }

    for post in posts_index:
        if current_slug and post["slug"] == current_slug:
            continue

        score = 0
        post_slug = post.get("slug", "")
        post_title = post.get("title", "")
        post_summary = post.get("summary", "")
        post_tags = {str(t).lower() for t in post.get("tags", [])}

        if current_arxiv_core and current_arxiv_core in post_slug.replace(".", "-"):
            score += 50

        common_tags = current_tag_set & post_tags
        score += len(common_tags) * 10

        post_keywords = {
            w for w in re.findall(r"[\w]+", (post_title + " " + post_summary).lower())
            if len(w) >= 2 and w not in stopwords
        }
        common_words = current_keywords & post_keywords
        score += len(common_words) * 2

        if len(common_tags) == 0 and len(common_words) < 3:
            continue

        physics_tags = {"物理学", "場の量子論", "素粒子論", "超弦理論", "数理物理", "数理物理学", "有効場の理論", "双対性", "入門解説", "トポロジカル場論", "量子情報"}
        business_cloud_tags = {"週4時間だけ働く", "ライフスタイル設計", "キャリア", "働き方", "書評", "aws", "インフラ", "セキュリティ", "cloudfront"}

        is_current_physics = bool(current_tag_set & {t.lower() for t in physics_tags})
        is_post_business_cloud = bool(post_tags & {t.lower() for t in business_cloud_tags})
        if is_current_physics and is_post_business_cloud:
            continue

        if score > 0:
            scored_posts.append((score, post))

    scored_posts.sort(key=lambda x: x[0], reverse=True)
    return [p[1] for p in scored_posts[:max_matches]]


def format_post_for_yagibrary(
    raw_markdown: str,
    paper: Dict[str, Any],
    quality: Dict[str, Any],
    rank: int = 1,
    time_offset_seconds: int = 0,
    history: Optional[List[Dict[str, Any]]] = None,
    relevant_posts: Optional[List[Dict[str, Any]]] = None,
    figures: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """yagibrary (Astro) の形式に合わせて論文記事を整形"""
    frontmatter_match = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", raw_markdown.strip(), re.DOTALL)
    parsed_meta = {}
    body = raw_markdown.strip()

    if frontmatter_match:
        yaml_content = frontmatter_match.group(1)
        body = frontmatter_match.group(2).strip()
        try:
            parsed_meta = yaml.safe_load(yaml_content) or {}
        except Exception as e:
            print(f"⚠️ Frontmatter YAML パース失敗: {e}")

    title = parsed_meta.get("title")
    if not title:
        h1_match = re.match(r"^#\s+(.+)$", body, re.MULTILINE)
        if h1_match:
            title = h1_match.group(1).strip()
            body = re.sub(r"^#\s+.+\n*", "", body, count=1).strip()
        else:
            title = f"【arXiv最新論文解説】{paper['title']}"

    body = re.sub(r"^#\s+.*?\n+", "", body).strip()

    summary = parsed_meta.get("summary")
    if not summary:
        summary = f"arXiv:{paper['arxiv_id']} 「{paper['title']}」の徹底解説。量子情報・物理の最新進展と筆者独自のオピニオンを交えて紐解きます。"

    tags = parsed_meta.get("tags")
    if not tags or not isinstance(tags, list):
        tags = ["物理学", "量子情報", paper["jev_metrics"].get("subfield", "理論物理")]

    cleaned_tags = normalize_tags(tags, genre="physics")

    jst = timezone(timedelta(hours=9))
    post_time = datetime.now(jst) + timedelta(seconds=time_offset_seconds)
    now_jst = post_time.strftime("%Y-%m-%dT%H:%M:%S+09:00")

    body = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", body)
    body = re.sub(r"(?<!\$)\$\$(?!\$)\s*([^\n]+?)\s*\$\$(?!\$)", r"\n\n$$\n\1\n$$\n\n", body)
    body = re.sub(r"\]\((/(?:posts|tags)/[^)/?#]+)\)", r"](\1/)", body)

    figs_to_embed = figures or paper.get("figures")
    body = embed_figures_in_markdown(body, figs_to_embed)

    related_section = ""
    if relevant_posts:
        rel_lines = []
        for rp in relevant_posts:
            s_short = rp.get('summary', '')[:90]
            desc = f" - {s_short}..." if s_short else ""
            rel_lines.append(f"- [{rp['title']}]({rp['url']}){desc}")
        related_section = f"""

---

### 🔗 あわせて読みたい当ブログの関連記事
{chr(10).join(rel_lines)}
"""

    # 内部採点レポート（.pdf名やJevスコア）は公開HTMLに出さず、ログにのみ記録
    revision_count = len(history) if history else 1
    print(f"📊 [arXiv 品質ログ] {paper['arxiv_id']} | score={quality.get('total_score', 0):.2f}/12.0 | revisions={revision_count}")

    frontmatter_dict = {
        "title": title,
        "date": now_jst,
        "summary": summary,
        "tags": cleaned_tags,
    }

    frontmatter_yaml = yaml.dump(
        frontmatter_dict,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False
    ).strip()

    return f"---\n{frontmatter_yaml}\n---\n\n{body}{related_section}"


def format_doc_post_for_yagibrary(
    raw_markdown: str,
    doc_info: Dict[str, Any],
    quality: Dict[str, Any],
    history: Optional[List[Dict[str, Any]]] = None,
    relevant_posts: Optional[List[Dict[str, Any]]] = None,
    figures: Optional[List[Dict[str, Any]]] = None,
    extra_tags: Optional[List[str]] = None,
) -> str:
    """yagibrary (Astro) の形式に合わせてドキュメント記事を整形"""
    clean_md = raw_markdown.strip()
    if clean_md.startswith("```"):
        clean_md = re.sub(r"^```(?:markdown)?\s*\n", "", clean_md)
        clean_md = re.sub(r"\n```\s*$", "", clean_md).strip()

    frontmatter_match = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", clean_md, re.DOTALL)
    parsed_meta = {}
    body = clean_md

    if frontmatter_match:
        yaml_content = frontmatter_match.group(1)
        body = frontmatter_match.group(2).strip()
        try:
            parsed_meta = yaml.safe_load(yaml_content) or {}
        except Exception as e:
            print(f"⚠️ Frontmatter YAML パース失敗: {e}")

    title = parsed_meta.get("title")
    if not title:
        h1_match = re.match(r"^#\s+(.+)$", body, re.MULTILINE)
        if h1_match:
            title = h1_match.group(1).strip()
            body = re.sub(r"^#\s+.+\n*", "", body, count=1).strip()
        else:
            title = f"【文献解説】{doc_info['title']}"

    body = re.sub(r"^#\s+.*?\n+", "", body).strip()

    genre = doc_info.get("genre", "general")
    summary = parsed_meta.get("summary")
    if not summary:
        if genre in ["business", "management"]:
            summary = f"『{doc_info['title']}』の解説記事。組織マネジメントの本質と実践フレームワークを独自のオピニオンを交えて紐解きます。"
        elif genre in ["tech", "engineering"]:
            summary = f"『{doc_info['title']}』の技術解説。アーキテクチャの核心とトレードオフを独自の視点で紐解きます。"
        elif genre in ["physics", "math"]:
            summary = f"『{doc_info['title']}』の解説記事。数理物理の深層と独自のオピニオンを交えて紐解きます。"
        elif genre in ["classics", "history", "humanities"]:
            summary = f"『{doc_info['title']}』の教養解説。古典の核心ドラマと現代への普遍的教訓を独自のオピニオンを交えて紐解きます。"
        else:
            summary = f"『{doc_info['title']}』の解説記事。核心の洞察と独自のオピニオンを交えて紐解きます。"

    tags = parsed_meta.get("tags")
    if not tags or not isinstance(tags, list):
        if genre in ["business", "management"]:
            tags = ["ビジネス", "マネジメント", "組織論", doc_info.get("subfield", "生産性")]
        elif genre in ["tech", "engineering"]:
            tags = ["エンジニアリング", "テクノロジー", "アーキテクチャ"]
        elif genre in ["physics", "math"]:
            tags = ["物理学", "数理物理", doc_info.get("subfield", "理論物理")]
        elif genre in ["classics", "history", "humanities"]:
            tags = ["古典", "歴史", "教養", "読書論考", "リーダーシップ"]
        else:
            tags = ["読書論考", "文献解説", "教養"]

    combined_raw_tags = (extra_tags if isinstance(extra_tags, list) else []) + tags
    cleaned_tags = normalize_tags(combined_raw_tags, genre=genre)

    jst = timezone(timedelta(hours=9))
    now_jst = datetime.now(jst).strftime("%Y-%m-%dT%H:%M:%S+09:00")

    body = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", body)
    body = re.sub(r"(?<!\$)\$\$(?!\$)\s*([^\n]+?)\s*\$\$(?!\$)", r"\n\n$$\n\1\n$$\n\n", body)
    body = re.sub(r"\]\((/(?:posts|tags)/[^)/?#]+)\)", r"](\1/)", body)

    figs_to_embed = figures or doc_info.get("figures")
    body = embed_figures_in_markdown(body, figs_to_embed)

    related_section = ""
    if relevant_posts:
        rel_lines = []
        for rp in relevant_posts:
            s_short = rp.get('summary', '')[:90]
            desc = f" - {s_short}..." if s_short else ""
            rel_lines.append(f"- [{rp['title']}]({rp['url']}){desc}")
        related_section = f"""

---

### 🔗 あわせて読みたい当ブログの関連記事
{chr(10).join(rel_lines)}
"""

    # 内部解析レポート（ローカル.pdfファイル名・Jevスコア）は公開HTMLに出さず、ログにのみ記録
    revision_count = len(history) if history else 1
    print(f"📊 [Doc 品質ログ] {doc_info.get('file_name', '-')} | genre={genre} | score={quality.get('total_score', 0):.2f}/12.0 | revisions={revision_count}")

    frontmatter_dict = {
        "title": title,
        "date": now_jst,
        "summary": summary,
        "tags": cleaned_tags,
    }

    frontmatter_yaml = yaml.dump(
        frontmatter_dict,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False
    ).strip()

    return f"---\n{frontmatter_yaml}\n---\n\n{body}{related_section}"
