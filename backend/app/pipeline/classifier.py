from __future__ import annotations

import re

MUSE_RE = re.compile(
    r"(?<![a-z0-9])(?:muse\.ai|meta(?:['’]s|的)?[-\s]*muse|muse\s+(?:from|by)\s+meta|"
    r"muse\s*(?:连接器|邀请码|个人智能体|个人助理|personal agent|telegram bridge))(?![a-z0-9])", re.I,
)

_CJK_LATIN_BOUNDARY = re.compile(
    r"(?<=[\u3400-\u9fff])(?=[a-zA-Z0-9])|(?<=[a-zA-Z0-9])(?=[\u3400-\u9fff])"
)

# Canonical AI industry entities across global & China ecosystems
ENTITY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("OpenAI", re.compile(r"\bopenai\b|chatgpt", re.I)),
    ("GPT", re.compile(r"\bgpt[-\s]?(?:[3-9](?:\.\d+)?o?|o[134])\b|\bo[134][-\s]?(?:mini|pro|preview)?\b", re.I)),
    ("Codex", re.compile(r"\bcodex\b", re.I)),
    ("Anthropic", re.compile(r"\banthropic\b", re.I)),
    ("Claude", re.compile(r"\bclaude\b", re.I)),
    ("Claude Code", re.compile(r"\bclaude[\s-]?code\b", re.I)),
    ("Google", re.compile(r"\bgoogle\b", re.I)),
    ("DeepMind", re.compile(r"\bdeepmind\b", re.I)),
    ("Gemini", re.compile(r"\bgemini\b|\bgemma\b|\bveo\b", re.I)),
    ("xAI", re.compile(r"\bxai\b|\bx\.ai\b|\bspacexsi\b", re.I)),
    ("Grok", re.compile(r"\bgrok\b", re.I)),
    ("Meta", re.compile(r"\bmeta\s+ai\b|\bmeta\b.*\bllama\b|\bllama[-\s]?[234]\b", re.I)),
    ("Meta Muse", MUSE_RE),
    ("DeepSeek", re.compile(r"\bdeepseek\b|深度求索", re.I)),
    ("Qwen", re.compile(r"\bqwen\b|通义千问", re.I)),
    ("Alibaba", re.compile(r"\balibaba\b|阿里云|通义", re.I)),
    ("Zhipu", re.compile(r"\bzhipu\b|\bglm[-\s]?[345]\b|智谱", re.I)),
    ("Moonshot", re.compile(r"\bmoonshot\b|\bkimi\b|月之暗面", re.I)),
    ("ByteDance", re.compile(r"\bbytedance\b|\bdoubao\b|\bseed[-\s]?[0-9]|字节跳动|豆包", re.I)),
    ("MiniMax", re.compile(r"\bminimax\b", re.I)),
    ("Tencent", re.compile(r"\bhunyuan\b|腾讯混元", re.I)),
    ("Baidu", re.compile(r"\bernie\b|文心一言|百度", re.I)),
    ("NVIDIA", re.compile(r"\bnvidia\b|\bcuda\b|\bblackwell\b|\brubin\b|英伟达", re.I)),
    ("Mistral", re.compile(r"\bmistral\b|\bmixtral\b", re.I)),
    ("Hugging Face", re.compile(r"\bhugging\s?face\b|\bhf\s+hub\b", re.I)),
    ("Cursor", re.compile(r"\bcursor\b(?:\s+(?:ai|ide|editor|agent|composer|tab))?", re.I)),
    ("OpenHands", re.compile(r"\bopenhands\b|\bopendevin\b", re.I)),
    ("Ollama", re.compile(r"\bollama\b", re.I)),
    ("vLLM", re.compile(r"\bvllm\b", re.I)),
    ("llama.cpp", re.compile(r"\bllama\.cpp\b|\bgguf\b", re.I)),
    ("LangChain", re.compile(r"\blangchain\b|\blanggraph\b", re.I)),
    ("Dify", re.compile(r"\bdify\b", re.I)),
    ("MCP", re.compile(r"\bmcp\b|model context protocol", re.I)),
    ("Perplexity", re.compile(r"\bperplexity\b", re.I)),
    ("Microsoft", re.compile(r"\bmicrosoft\b|\bcopilot\b|\bazure\s+ai\b", re.I)),
    ("Apple", re.compile(r"\bapple\s+intelligence\b|\bmlx\b", re.I)),
]

# Company-level entities used to avoid falsely merging separate vendor announcements
VENDOR_ENTITIES = {
    "OpenAI",
    "Anthropic",
    "Google",
    "xAI",
    "Meta",
    "DeepSeek",
    "Alibaba",
    "Zhipu",
    "Moonshot",
    "ByteDance",
    "MiniMax",
    "NVIDIA",
    "Mistral",
}

MAJOR_ENTITIES = {
    "OpenAI",
    "Anthropic",
    "Google",
    "DeepMind",
    "xAI",
    "DeepSeek",
    "Qwen",
    "Claude",
    "GPT",
    "Gemini",
    "Grok",
    "NVIDIA",
    "Meta",
    "Claude Code",
    "Codex",
}

AI_RELEVANCE_RE = re.compile(
    r"(?<![a-zA-Z0-9])("
    r"ai|llm|llms|gpt|chatgpt|claude|gemini|grok|deepseek|qwen|llama|mistral|openai|anthropic|deepmind|"
    r"xai|x\.ai|spacexsi|river-1|antigravity|opus\s+[345](?:\.\d+)?|sonnet\s+[345](?:\.\d+)?|world\s+models?|"
    r"perplexity|midjourney|elevenlabs|windsurf|chatbot|chatbots|sam\s+altman|dario\s+amodei|karpathy|"
    r"hugging\s?face|transformer|diffusion|multimodal|reasoning\s+model|agent|agentic|mcp|"
    r"model\s+context\s+protocol|vllm|ollama|cursor|codex|copilot|(?-i:RAG)|retrieval[- ]augmented|"
    r"rag\s+(?:pipeline|system|agent|retrieval|vector|chunk|eval)|embedding|fine-?tun|"
    r"benchmark|token|inference|neural|machine\s+learning|foundation\s+model|open-?weight|"
    r"sora|veo|kimi|glm|doubao|minimax|langchain|langgraph|openhands|dify|openclaw|nvidia|gpu"
    r")(?![a-zA-Z0-9])|大模型|人工智能|智能体|多模态|推理模型|开源模型|算力|提示词|编程助手|"
    r"机器学习|深度学习|神经网络|具身智能|世界模型|反重力|千问|通义|智谱|豆包|文心|混元|月之暗面",
    re.I,
)

# Stricter AI headline matcher for general non-AI feeds (V2EX, IT之家, OSChina, general tech media, etc.)
# Excludes ambiguous standalone words (token/cursor/agent/gpu) that cause off-topic forum noise.
TITLE_AI_RELEVANCE_RE = re.compile(
    r"(?<![a-zA-Z0-9])("
    r"ai|llm|llms|gpt|chatgpt|claude|gemini|grok|deepseek|qwen|llama|mistral|openai|anthropic|deepmind|"
    r"xai|x\.ai|spacexsi|river-1|antigravity|opus\s+[345](?:\.\d+)?|sonnet\s+[345](?:\.\d+)?|world\s+models?|"
    r"perplexity|midjourney|elevenlabs|windsurf|chatbot|chatbots|sam\s+altman|dario\s+amodei|karpathy|"
    r"hugging\s?face|transformer|diffusion|multimodal|reasoning\s+model|agentic|mcp|"
    r"model\s+context\s+protocol|vllm|ollama|codex|copilot|(?-i:RAG)|retrieval[- ]augmented|"
    r"rag\s+(?:pipeline|system|agent|retrieval|vector|chunk|eval)|embedding|fine-?tun|"
    r"foundation\s+model|open-?weight|sora|veo|kimi|glm|doubao|minimax|langchain|langgraph|"
    r"openhands|dify|openclaw|cursor\s*(?:ai|ide|tab|agent)|ai\s+agent|coding\s+agent|nvidia|blackwell|cuda"
    r")(?![a-zA-Z0-9])|大模型|人工智能|智能体|多模态|推理模型|开源模型|算力|提示词|编程助手|"
    r"机器学习|深度学习|神经网络|具身智能|世界模型|反重力|千问|通义|智谱|豆包|文心|混元|月之暗面|英伟达",
    re.I,
)

CATEGORY_RULES: list[tuple[str, re.Pattern[str]]] = [
    (
        "ai_coding",
        re.compile(
            r"\b(claude[\s-]?code|codex|cursor|windsurf|openhands|copilot|swe-?bench|code\s+generation|"
            r"coding\s+agent|ide|devin)\b|编程|代码生成|开发工具",
            re.I,
        ),
    ),
    (
        "model_release",
        re.compile(
            r"\b(introduc(?:ing|es)|announc(?:ing|es)|releas(?:ing|es|ed)|launch(?:ing|es|ed)|"
            r"new\s+model|open-?weight|weights|context\s+window|benchmark|pricing|api\s+model|"
            r"gpt-?[45]|claude\s+[34]|gemini\s+[23]|grok\s+[234]|deepseek-?[rv]|qwen-?[23]|llama\s+[34])\b|"
            r"发布.*模型|新模型|开源.*模型|模型升级|模型降价",
            re.I,
        ),
    ),
    (
        "agent",
        re.compile(
            r"\b(agent|agentic|mcp|model\s+context\s+protocol|tool\s+use|workflow|computer\s+use|"
            r"browser\s+use|multi-?agent|autonomous|langgraph|dify)\b|智能体|工作流",
            re.I,
        ),
    ),
    (
        "funding",
        re.compile(
            r"\b(raises?|raised|funding|valuation|series\s+[a-e]|acquir(?:es|ed|ing)|acquisition|"
            r"ipo|invest(?:s|ed|ment))\b|融资|估值|收购|投资",
            re.I,
        ),
    ),
    (
        "policy",
        re.compile(
            r"\b(regulation|policy|lawsuit|copyright|safety|governance|ban|export\s+control|"
            r"senate|eu\s+ai\s+act|antitrust|alignment)\b|监管|法案|版权|安全|治理|诉讼",
            re.I,
        ),
    ),
    (
        "research",
        re.compile(
            r"\b(arxiv|paper|research|preprint|theorem|ablation|training\s+method|rlhf|grpo|"
            r"reinforcement\s+learning|scaling\s+law|architecture)\b|论文|研究|算法|架构",
            re.I,
        ),
    ),
    (
        "opensource",
        re.compile(
            r"\b(open[\s-]?source|github|release\s+v\d|hugging\s?face|apache|mit\s+license|"
            r"ollama|vllm|llama\.cpp|gguf)\b|开源|仓库",
            re.I,
        ),
    ),
    (
        "product",
        re.compile(
            r"\b(feature|update|app|api|sdk|voice|search|canvas|projects|memory|pricing|tier)\b|"
            r"产品|功能更新|上线",
            re.I,
        ),
    ),
]


def is_ai_relevant(title: str, excerpt: str = "", *, title_only: bool = False) -> bool:
    if MUSE_RE.search((title or "") if title_only else f"{title} {excerpt[:240]}"):
        return True
    if title_only:
        return bool(TITLE_AI_RELEVANCE_RE.search(title or ""))
    combined = f"{title} {excerpt[:240]}"
    return bool(AI_RELEVANCE_RE.search(combined))


def extract_entities(title: str, excerpt: str = "", default_entities: list[str] | None = None) -> list[str]:
    # Unicode word boundaries join Latin product names to adjacent Chinese characters.
    combined = _CJK_LATIN_BOUNDARY.sub(" ", f"{title}\n{excerpt[:400]}")
    found: list[str] = []
    seen: set[str] = set()

    for name, pattern in ENTITY_PATTERNS:
        if pattern.search(combined):
            if name not in seen:
                seen.add(name)
                found.append(name)

    if default_entities:
        for name in default_entities:
            if name and name not in seen:
                seen.add(name)
                found.append(name)

    # Keep Cursor only if AI context is present (avoid matching generic DB/UI cursor)
    if "Cursor" in found and not re.search(r"\b(cursor\s+(?:ai|ide|editor|agent|tab)|anysphere|coding|ai)\b", combined, re.I):
        found = [e for e in found if e != "Cursor"]

    return found[:8]


def classify_category(title: str, excerpt: str = "", default_category: str = "industry") -> str:
    if MUSE_RE.search(title or ""):
        return "agent"
    if (re.search(r"发布|上线|推出|开放权重|正式更新", title or "")
            and re.search(r"(?<![a-z0-9])(?:deepseek|qwen|gpt|gemini|grok|glm|kimi|llama|claude)[ -]*[vkr]?\d", title or "", re.I)
            and not re.search(r"传闻|据传|爆料|即将|预测|测评|实测|对比|[?？]", title or "")):
        return "model_release"
    title = _CJK_LATIN_BOUNDARY.sub(" ", title or "")
    # Title carries stronger signal than excerpt
    for category, pattern in CATEGORY_RULES:
        if pattern.search(title):
            return category
    for category, pattern in CATEGORY_RULES:
        if pattern.search(excerpt[:360]):
            return category
    return default_category or "industry"
