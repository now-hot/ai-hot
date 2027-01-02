from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import MonitoredAccount

ACCOUNT_ROLE_LABELS: dict[str, str] = {
    "company": "公司",
    "founder": "创始人",
    "researcher": "研究员",
    "developer": "开发者",
    "blogger": "博主",
    "investor": "投资人",
    "cn_creator": "中文创作者",
}


def _acct(
    handle: str,
    display_name: str,
    role: str,
    organization: str = "",
    tags: list[str] | None = None,
    bio: str = "",
    *,
    x_handle: str | None = None,
    rest_id: str = "",
    bsky_actor: str = "",
    rss_url: str = "",
    github_repo: str = "",
    entities: list[str] | None = None,
    priority: int = 85,
    is_official: bool = False,
) -> dict:
    xh = handle if x_handle is None else x_handle
    spec: dict = {
        "handle": handle,
        "display_name": display_name,
        "role": role,
        "organization": organization,
        "domain_tags": tags or [],
        "bio": bio,
        "x_handle": xh,
        "bsky_actor": bsky_actor,
        "rss_url": rss_url,
        "github_repo": github_repo,
        "entity_aliases": entities or ([organization] if organization else []),
        "priority": priority,
        "poll_interval_minutes": 10 if priority >= 94 else 15 if priority >= 86 else 25,
        "is_official": is_official or role == "company",
        "status": "active",
    }
    if rest_id:
        spec["connector_state_json"] = {"fx": {"rest_id": rest_id, "schema_ver": 2}}
    return spec


INITIAL_MONITORED_ACCOUNTS: list[dict] = [
    # === 1. AI 公司官方账号 (company) ===
    _acct("OpenAI", "OpenAI", "company", "OpenAI", ["GPT", "Codex", "Agent"], "OpenAI 官方动态与产品模型发布",
          rss_url="https://openai.com/news/rss.xml", entities=["OpenAI", "GPT", "Codex"], priority=100, is_official=True),
    _acct("OpenAIDevs", "OpenAI Developers", "company", "OpenAI", ["API", "SDK", "Agent"], "OpenAI 开发者平台与 API 更新",
          rss_url="https://openai.com/products/release-notes/rss.xml", github_repo="openai/codex", entities=["OpenAI", "Codex"], priority=97, is_official=True),
    _acct("AnthropicAI", "Anthropic", "company", "Anthropic", ["Claude", "Agent", "Safety"], "Anthropic 官方研究与 Claude 模型动态",
          bsky_actor="anthropic.com", rss_url="https://claude.com/changelog/rss.xml", github_repo="anthropics/claude-code", entities=["Anthropic", "Claude", "Claude Code"], priority=100, is_official=True),
    _acct("claudeai", "Claude", "company", "Anthropic", ["Claude", "Claude Code"], "Claude 官方产品与编程助手更新",
          entities=["Anthropic", "Claude", "Claude Code"], priority=96, is_official=True),
    _acct("ClaudeDevs", "Claude Developers", "company", "Anthropic", ["Claude API", "Claude Code", "MCP"], "Anthropic 官方开发者平台、Artifacts、MCP 与 Claude Code 更新",
          entities=["Anthropic", "Claude", "Claude Code", "MCP"], priority=96, is_official=True),
    _acct("GoogleDeepMind", "Google DeepMind", "company", "Google DeepMind", ["Gemini", "Research"], "Google DeepMind 前沿模型与科学智能研究",
          rss_url="https://deepmind.google/blog/rss.xml", entities=["Google", "DeepMind", "Gemini"], priority=99, is_official=True),
    _acct("GoogleAI", "Google AI", "company", "Google", ["Gemini", "AI Studio"], "Google AI 产品、API 与生态动态",
          rss_url="https://blog.google/technology/ai/rss/", entities=["Google", "Gemini"], priority=96, is_official=True),
    _acct("GeminiApp", "Google Gemini", "company", "Google", ["Gemini", "Multimodal"], "Gemini 应用与多模态进展",
          rss_url="https://blog.google/products-and-platforms/products/gemini/rss/", entities=["Google", "Gemini"], priority=94, is_official=True),
    _acct("GoogleAIStudio", "Google AI Studio", "company", "Google", ["AI Studio", "Gemini API", "Developer"], "Google AI Studio 实验模型上架、免费额度与开发者 API 首发更新",
          entities=["Google", "Gemini"], priority=95, is_official=True),
    _acct("GoogleLabs", "Google Labs", "company", "Google", ["Google Labs", "NotebookLM", "Agents"], "Google 官方 AI 创新实验室与最新实验工具首发",
          entities=["Google", "Gemini"], priority=92, is_official=True),
    _acct("antigravity", "Google Antigravity", "company", "Google DeepMind", ["Coding Agent", "IDE", "DeepMind"], "Google DeepMind 旗下 Agent 优先软件开发平台官方动态",
          entities=["Google", "DeepMind", "Gemini"], priority=95, is_official=True),
    _acct("xai", "xAI", "company", "xAI", ["Grok", "Compute"], "xAI 与 Grok 官方发布",
          x_handle="grok", entities=["xAI", "Grok"], priority=96, is_official=True),
    _acct("AIatMeta", "Meta AI", "company", "Meta", ["Llama", "Open-Weight"], "Meta AI 与 Llama 开源模型官方动态",
          rss_url="https://engineering.fb.com/category/ml-applications/feed/", entities=["Meta"], priority=96, is_official=True),
    _acct("deepseek_ai", "DeepSeek", "company", "DeepSeek", ["DeepSeek", "Reasoning", "Open-Weight"], "深度求索 DeepSeek 官方模型与开源系统发布",
          entities=["DeepSeek"], priority=99, is_official=True),
    _acct("Alibaba_Qwen", "Qwen (通义千问)", "company", "Alibaba", ["Qwen", "Open-Weight", "Coding"], "阿里通义千问 Qwen 官方模型与开源进展",
          rss_url="https://qwenlm.github.io/blog/index.xml", github_repo="QwenLM/Qwen3", entities=["Qwen", "Alibaba"], priority=98, is_official=True),
    _acct("huggingface", "Hugging Face", "company", "Hugging Face", ["OpenSource", "Models", "Papers"], "Hugging Face 开源模型、数据集与推理生态",
          bsky_actor="huggingface.bsky.social", rss_url="https://huggingface.co/blog/feed.xml", entities=["Hugging Face"], priority=97, is_official=True),
    _acct("NVIDIAAI", "NVIDIA AI", "company", "NVIDIA", ["GPU", "CUDA", "Inference"], "NVIDIA 算力芯片、CUDA 与推理软硬件动态",
          rss_url="https://blogs.nvidia.com/blog/category/deep-learning/feed/", entities=["NVIDIA"], priority=95, is_official=True),
    _acct("MistralAI", "Mistral AI", "company", "Mistral", ["Mistral", "Open-Weight"], "Mistral AI 模型与企业服务发布",
          entities=["Mistral"], priority=93, is_official=True),
    _acct("cursor_ai", "Cursor", "company", "Anysphere", ["AI Coding", "IDE", "Agent"], "Cursor AI 编辑器官方发布与更新日志",
          x_handle="", rss_url="https://cursor.com/changelog/rss.xml", entities=["Cursor"], priority=96, is_official=True),
    _acct("perplexity_ai", "Perplexity", "company", "Perplexity", ["AI Search", "Agent"], "Perplexity AI 搜索与深度研究产品动态",
          entities=["Perplexity"], priority=92, is_official=True),
    _acct("ollama", "Ollama", "company", "Ollama", ["Local LLM", "Inference"], "Ollama 本地模型运行引擎更新",
          github_repo="ollama/ollama", entities=["Ollama"], priority=93, is_official=True),
    _acct("vllm_project", "vLLM", "company", "vLLM", ["Inference", "Serving", "GPU"], "vLLM 高吞吐大模型推理引擎官方账号",
          github_repo="vllm-project/vllm", entities=["vLLM"], priority=92, is_official=True),
    _acct("lmsysorg", "LMSYS Org", "company", "LMSYS", ["Chatbot Arena", "SGLang", "Eval"], "LMSYS Chatbot Arena 盲测榜单与 SGLang 推理团队",
          github_repo="sgl-project/sglang", entities=["SGLang"], priority=93, is_official=True),
    _acct("LangChainAI", "LangChain", "company", "LangChain", ["Agent", "LangGraph", "Workflow"], "LangChain 与 LangGraph Agent 框架官方动态",
          x_handle="LangChain", bsky_actor="langchain.bsky.social", rss_url="https://blog.langchain.dev/rss/", github_repo="langchain-ai/langgraph", entities=["LangChain"], priority=91, is_official=True),
    _acct("vercel", "Vercel", "company", "Vercel", ["AI SDK", "v0", "Web"], "Vercel AI SDK 与 v0 生成式前端更新",
          rss_url="https://vercel.com/atom", entities=["Vercel"], priority=89, is_official=True),
    _acct("OpenRouterAI", "OpenRouter", "company", "OpenRouter", ["API", "Pricing", "Routing"], "OpenRouter 新模型上线与价格吞吐风向标",
          x_handle="OpenRouter", entities=["OpenRouter"], priority=92, is_official=True),
    _acct("ArtificialAnlys", "Artificial Analysis", "company", "Artificial Analysis", ["Benchmark", "Latency", "Pricing"], "全球大模型质量、速度与价格独立评测机构",
          entities=["Artificial Analysis"], priority=93, is_official=True),
    _acct("dify_ai", "Dify.AI", "company", "Dify", ["Agent", "LLMOps", "OpenSource"], "Dify 开源 Agent 工作流平台动态",
          github_repo="langgenius/dify", entities=["Dify"], priority=88, is_official=True),
    _acct("AllHandsAI", "OpenHands", "company", "All Hands AI", ["Coding Agent", "OpenSource"], "OpenHands (原 OpenDevin) 开源自主编程 Agent",
          x_handle="OpenHandsDev", github_repo="All-Hands-AI/OpenHands", entities=["OpenHands"], priority=88, is_official=True),
    _acct("cline", "Cline", "company", "Cline", ["Coding Agent", "IDE", "MCP"], "Cline 开源 IDE 编程 Agent 官方更新",
          github_repo="cline/cline", entities=["Cline"], priority=88, is_official=True),
    _acct("ModelContextPrt", "Model Context Protocol", "company", "MCP", ["MCP", "Agent", "Tool Use"], "MCP 模型上下文协议官方更新与 SDK 进展",
          x_handle="", rss_url="https://blog.modelcontextprotocol.io/index.xml", github_repo="modelcontextprotocol/python-sdk", entities=["MCP"], priority=93, is_official=True),
    _acct("MoonshotAI", "Moonshot AI (Kimi)", "company", "Moonshot", ["Kimi", "Reasoning"], "月之暗面 Kimi 官方海外与技术发布",
          entities=["Moonshot"], priority=91, is_official=True),
    _acct("ZhipuAI", "Zhipu AI (GLM)", "company", "Zhipu", ["GLM", "Agent", "Open-Weight"], "智谱 GLM 系列模型与 Agent 官方动态",
          github_repo="THUDM/GLM-4", entities=["Zhipu"], priority=90, is_official=True),
    _acct("MiniMax__AI", "MiniMax", "company", "MiniMax", ["MiniMax", "Audio", "Video"], "MiniMax 多模态与长上下文模型官方账号",
          entities=["MiniMax"], priority=89, is_official=True),
    _acct("MicrosoftAI", "Microsoft AI", "company", "Microsoft", ["Copilot", "Azure AI"], "微软 AI 产品与研究官方动态",
          rss_url="https://blogs.microsoft.com/ai/feed/", entities=["Microsoft"], priority=90, is_official=True),
    _acct("CloudflareDev", "Cloudflare Developers", "company", "Cloudflare", ["Workers AI", "MCP", "Edge"], "Cloudflare Workers AI 与边缘 Agent 基础设施",
          rss_url="https://blog.cloudflare.com/tag/ai/rss/", entities=["Cloudflare"], priority=87, is_official=True),
    _acct("thinkymachines", "Thinking Machines", "company", "Thinking Machines", ["Frontier Lab", "Tinker API"], "Mira Murati 创立的前沿 AI 实验室官方发布",
          priority=94, is_official=True),
    _acct("cognition", "Cognition (Devin)", "company", "Cognition", ["Devin", "Coding Agent"], "首个自主 AI 软件工程师 Devin 研发团队官方动态",
          priority=92, is_official=True),
    _acct("SpaceXSI", "SpaceX Super Intelligence", "company", "SpaceXSI / xAI", ["Grok", "Frontier Lab", "Compute"], "SpaceX 与 xAI 超级智能实验室官方发布（Grok 前沿模型与工程基准首发）",
          rest_id="1661523610111193088", entities=["xAI", "Grok"], priority=98, is_official=True),
    _acct("river_ai_inc", "River AI", "company", "River AI", ["Open-Weight", "Foundation Model"], "2.66T 参数高效预训练前沿开源基础模型 River-1 研发团队",
          rest_id="2060421403355357184", priority=93, is_official=True),
    _acct("perplexitydevs", "Perplexity Developers", "company", "Perplexity", ["API", "CLI", "Coding Agent"], "Perplexity 官方开发者平台、CLI 与 Agent 工具集成更新",
          rest_id="1902403003887284224", entities=["Perplexity"], priority=90, is_official=True),
    _acct("vercel_dev", "Vercel Developers", "company", "Vercel", ["AI SDK", "v0", "WebGPU"], "Vercel 开发者工程团队，AI SDK、vgpu 与前端编码 Agent 工具链动态",
          rest_id="1333485844053839878", entities=["Vercel"], priority=90, is_official=True),
    _acct("SandAI_HQ", "Sand.ai", "company", "Sand.ai", ["Video Model", "Open-Weight", "Multimodal"], "482B 参数开源前沿视频生成基础模型 MAGI-2 研发团队",
          rest_id="1904872379471585282", priority=88, is_official=True),

    # === 2. 创始人及核心高管 (founder) ===
    _acct("sama", "Sam Altman", "founder", "OpenAI", ["OpenAI", "GPT", "Strategy"], "OpenAI CEO，模型发布预告与战略思考",
          entities=["OpenAI", "GPT"], priority=98),
    _acct("gdb", "Greg Brockman", "founder", "OpenAI", ["OpenAI", "Engineering", "Codex"], "OpenAI 总裁兼联合创始人，关注工程与推理扩展",
          entities=["OpenAI", "GPT", "Codex"], priority=95),
    _acct("kevinweil", "Kevin Weil", "founder", "OpenAI", ["OpenAI", "Product"], "OpenAI 首席产品官 CPO，第一时间分享新功能",
          entities=["OpenAI", "GPT"], priority=92),
    _acct("DarioAmodei", "Dario Amodei", "founder", "Anthropic", ["Anthropic", "Claude", "Safety"], "Anthropic CEO 兼联合创始人",
          entities=["Anthropic", "Claude"], priority=96),
    _acct("mikeyk", "Mike Krieger", "founder", "Anthropic", ["Anthropic", "Claude", "Product"], "Anthropic CPO（Instagram 联合创始人），专注 Claude 产品体验",
          entities=["Anthropic", "Claude"], priority=92),
    _acct("demishassabis", "Demis Hassabis", "founder", "Google DeepMind", ["DeepMind", "Gemini", "Science"], "Google DeepMind CEO，诺贝尔奖得主",
          entities=["Google", "DeepMind", "Gemini"], priority=95),
    _acct("elonmusk", "Elon Musk", "founder", "xAI", ["xAI", "Grok", "Compute"], "xAI 创始人，算力集群与 Grok 进展",
          entities=["xAI", "Grok"], priority=94),
    _acct("ClementDelangue", "Clem Delangue", "founder", "Hugging Face", ["OpenSource", "Hugging Face"], "Hugging Face CEO，开源大模型生态核心推动者",
          bsky_actor="clem.hf.co", entities=["Hugging Face"], priority=93),
    _acct("Thom_Wolf", "Thomas Wolf", "founder", "Hugging Face", ["Hugging Face", "Research", "OpenSource"], "Hugging Face 联合创始人兼首席科学官",
          bsky_actor="thomwolf.bsky.social", entities=["Hugging Face"], priority=91),
    _acct("rauchg", "Guillermo Rauch", "founder", "Vercel", ["Vercel", "AI SDK", "AI Coding"], "Vercel CEO，AI Web 应用与开发工具风向",
          entities=["Vercel"], priority=90),
    _acct("hwchase17", "Harrison Chase", "founder", "LangChain", ["LangChain", "Agent", "Memory"], "LangChain CEO，Agent 架构与工程实践一线分享",
          entities=["LangChain"], priority=91),
    _acct("jerryjliu0", "Jerry Liu", "founder", "LlamaIndex", ["RAG", "Document AI", "Agent"], "LlamaIndex 联合创始人兼 CEO",
          entities=["LlamaIndex"], priority=88),
    _acct("AravSrinivas", "Aravind Srinivas", "founder", "Perplexity", ["Perplexity", "AI Search"], "Perplexity CEO，AI 搜索与浏览器入口演进",
          entities=["Perplexity"], priority=90),
    _acct("amasad", "Amjad Masad", "founder", "Replit", ["Coding Agent", "Vibe Coding"], "Replit CEO，自然语言构建应用与 Agent 实践",
          priority=88),
    _acct("arthurmensch", "Arthur Mensch", "founder", "Mistral", ["Mistral", "Open-Weight"], "Mistral AI 联合创始人兼 CEO",
          entities=["Mistral"], priority=89),
    _acct("garrytan", "Garry Tan", "founder", "Y Combinator", ["YC", "Startups", "AI Coding"], "Y Combinator 总裁兼 CEO，AI 创业生态一手观察",
          priority=88),
    _acct("ycombinator", "Y Combinator", "founder", "Y Combinator", ["YC", "Startups", "Funding"], "YC 官方创业孵化动态与 AI 批次趋势",
          priority=89),
    _acct("sundarpichai", "Sundar Pichai", "founder", "Google", ["Google", "Gemini"], "Google 与 Alphabet CEO",
          entities=["Google", "Gemini"], priority=91),
    _acct("satyanadella", "Satya Nadella", "founder", "Microsoft", ["Microsoft", "Copilot", "Azure"], "微软董事长兼 CEO",
          entities=["Microsoft"], priority=91),
    _acct("jackclarkSF", "Jack Clark", "founder", "Anthropic", ["Policy", "Import AI", "Anthropic"], "Anthropic 联合创始人，Import AI 深度周报作者",
          rss_url="https://importai.substack.com/feed", entities=["Anthropic"], priority=91),
    _acct("miramurati", "Mira Murati", "founder", "Thinking Machines", ["Frontier Lab", "Product"], "Thinking Machines Lab 创始人、前 OpenAI CTO",
          priority=95),
    _acct("alexandr_wang", "Alexandr Wang", "founder", "Meta", ["Meta AI", "Superintelligence", "Data"], "Meta 首席 AI 官 (CAIO) 兼超智能实验室创始人、Scale AI 创始人",
          entities=["Meta"], priority=95),
    _acct("joshwoodward", "Josh Woodward", "founder", "Google", ["Google Labs", "Gemini App", "NotebookLM"], "Google Labs、Gemini App 与 Google AI Studio 副总裁，高频发布新品演示",
          entities=["Google", "Gemini"], priority=95),
    _acct("koraykv", "Koray Kavukcuoglu", "founder", "Google DeepMind", ["Gemini", "Architecture", "DeepMind"], "Google 首席 AI 架构师兼 Google DeepMind 高级副总裁",
          entities=["Google", "DeepMind", "Gemini"], priority=93),
    _acct("_mohansolo", "Varun Mohan", "founder", "Google DeepMind", ["Antigravity", "Coding Agent", "DeepMind"], "Google DeepMind Antigravity 核心负责人（前 Windsurf CEO）",
          entities=["Google", "DeepMind", "Gemini"], priority=94),
    _acct("ScottWu46", "Scott Wu", "founder", "Cognition", ["Devin", "Coding Agent"], "Cognition 联合创始人兼 CEO，Devin 自主编程 Agent 负责人",
          priority=90),
    _acct("AndrewYNg", "Andrew Ng (吴恩达)", "founder", "DeepLearning.AI", ["Agentic Workflow", "Education", "AI Fund"], "DeepLearning.AI 与 AI Fund 创始人、斯坦福教授",
          priority=92),
    _acct("ilyasut", "Ilya Sutskever", "founder", "Safe Superintelligence (SSI)", ["Superintelligence", "Scaling", "Research"], "SSI 联合创始人、前 OpenAI 联合创始人兼首席科学家",
          rest_id="1720046887", priority=96),
    _acct("mustafasuleyman", "Mustafa Suleyman", "founder", "Microsoft AI", ["Microsoft AI", "Copilot", "Strategy"], "Microsoft AI CEO、DeepMind 与 Inflection AI 联合创始人",
          rest_id="2314443930", entities=["Microsoft"], priority=95),
    _acct("drfeifei", "Fei-Fei Li (李飞飞)", "founder", "World Labs / Stanford", ["Spatial Intelligence", "World Models", "Vision"], "World Labs 联合创始人、斯坦福 HAI 联席院长，空间智能与世界模型领军学者",
          rest_id="130745589", priority=94),
    _acct("pirroh", "Michele Catasta", "founder", "Replit", ["Coding Agent", "Multi-Agent", "Vibe Coding"], "Replit 总裁兼 AI 负责人，主导自主编程 Agent 编排与产品落地",
          rest_id="19888273", priority=89),

    # === 3. AI 研究人员 (researcher) ===
    _acct("karpathy", "Andrej Karpathy", "researcher", "Eureka Labs", ["LLM", "Education", "AI Coding"], "前 OpenAI 联合创始人、Tesla AI 总监，LLM 与 Vibe Coding 风向标",
          bsky_actor="karpathy.bsky.social", priority=99),
    _acct("ylecun", "Yann LeCun", "researcher", "Meta FAIR", ["World Models", "JEPA", "OpenSource"], "图灵奖得主、Meta 首席 AI 科学家",
          entities=["Meta"], priority=94),
    _acct("JeffDean", "Jeff Dean", "researcher", "Google DeepMind", ["Google", "Gemini", "Systems"], "Google 首席科学家，大规模机器学习系统奠基人",
          bsky_actor="jeffdean.bsky.social", entities=["Google", "DeepMind", "Gemini"], priority=94),
    _acct("DrJimFan", "Jim Fan", "researcher", "NVIDIA", ["Embodied AI", "Robotics", "Agent"], "NVIDIA 高级研究科学家，具身智能与基础智能体负责人",
          entities=["NVIDIA"], priority=93),
    _acct("rasbt", "Sebastian Raschka", "researcher", "Ahead of AI", ["LLM Architecture", "Reasoning", "Training"], "《从零构建大模型》作者，深度拆解最新开源架构与推理技术",
          bsky_actor="rasbt.bsky.social", rss_url="https://magazine.sebastianraschka.com/feed", priority=94),
    _acct("natolambert", "Nathan Lambert", "researcher", "Allen AI (Ai2)", ["RLHF", "Post-Training", "Open-Weight"], "Ai2 后训练研究负责人，Interconnects 专栏主笔",
          bsky_actor="natolambert.bsky.social", rss_url="https://www.interconnects.ai/feed", priority=94),
    _acct("_jasonwei", "Jason Wei", "researcher", "OpenAI", ["Chain-of-Thought", "Reasoning", "Scaling"], "思维链 CoT 与推理范式核心研究者",
          entities=["OpenAI"], priority=92),
    _acct("polynoamial", "Noam Brown", "researcher", "OpenAI", ["Test-Time Compute", "Reasoning"], "OpenAI 推理与博弈多步思考研究核心成员",
          entities=["OpenAI", "GPT"], priority=92),
    _acct("AmandaAskell", "Amanda Askell", "researcher", "Anthropic", ["Claude", "Alignment", "Character"], "Anthropic 模型性格对齐与系统提示词负责人",
          bsky_actor="askell.bsky.social", entities=["Anthropic", "Claude"], priority=90),
    _acct("alexalbert__", "Alex Albert", "researcher", "Anthropic", ["Claude", "Prompting", "Developer Relations"], "Anthropic Claude Relations 负责人，一手实战用法与评测",
          entities=["Anthropic", "Claude"], priority=91),
    _acct("_philschmid", "Philipp Schmid", "researcher", "Google DeepMind", ["Gemini", "Inference", "Open-Weight"], "前 Hugging Face 技术负责人、现 DeepMind AI 开发者生态专家",
          entities=["Google", "Gemini", "Hugging Face"], priority=91),
    _acct("mervenoyann", "Merve Noyan", "researcher", "Hugging Face", ["VLM", "Multimodal", "OpenSource"], "Hugging Face 多模态与视觉语言模型开源专家",
          entities=["Hugging Face"], priority=89),
    _acct("linoy_tsaban", "Linoy Tsaban", "researcher", "Hugging Face", ["Diffusion", "Video", "Multimodal"], "Hugging Face 生成式视觉与视频模型开源研究员",
          entities=["Hugging Face"], priority=88),
    _acct("osanseviero", "Omar Sanseviero", "researcher", "Google DeepMind", ["Open-Weight", "Gemma", "Gemini"], "前 Hugging Face 首席开源官，现 Google DeepMind",
          bsky_actor="osanseviero.bsky.social", entities=["Google", "Gemini", "Hugging Face"], priority=89),
    _acct("awnihannun", "Awni Hannun", "researcher", "Apple", ["MLX", "Apple Silicon", "Local LLM"], "Apple ML 研究员，MLX 端侧推理核心作者",
          bsky_actor="awnihannun.bsky.social", rss_url="https://machinelearning.apple.com/rss.xml", entities=["Apple"], priority=90),
    _acct("tri_dao", "Tri Dao", "researcher", "Together AI / Princeton", ["FlashAttention", "CUDA", "Kernels"], "FlashAttention 作者，底层算子加速核心学者",
          priority=90),
    _acct("Tim_Dettmers", "Tim Dettmers", "researcher", "Ai2 / CMU", ["Quantization", "bitsandbytes", "QLoRA"], "QLoRA 与 bitsandbytes 作者，量化与算力性价比权威",
          priority=89),
    _acct("JunyangLin", "Junyang Lin (林俊旸)", "researcher", "Alibaba Qwen", ["Qwen", "Open-Weight", "Coding"], "阿里通义千问 Qwen 技术核心负责人",
          entities=["Qwen", "Alibaba"], priority=94),
    _acct("BinyuanHui", "Binyuan Hui", "researcher", "Alibaba Qwen", ["Qwen Coder", "AI Coding"], "Qwen-Coder 代码大模型核心研究者",
          x_handle="huybery", entities=["Qwen", "Alibaba"], priority=90),
    _acct("thsottiaux", "Tibo (Thibault Sottiaux)", "researcher", "OpenAI", ["Codex", "ChatGPT", "OpenAI"], "OpenAI Codex 与 ChatGPT 核心工程负责人，高频发布新模型与算力集群实时预告",
          entities=["OpenAI", "GPT", "Codex"], priority=97),
    _acct("markchen90", "Mark Chen", "researcher", "OpenAI", ["OpenAI", "Frontier Models", "Reasoning"], "OpenAI 首席研究官 (CRO)，主导新一代旗舰推理与多模态研发",
          entities=["OpenAI", "GPT"], priority=95),
    _acct("lilianweng", "Lilian Weng (翁荔)", "researcher", "OpenAI", ["OpenAI", "Safety", "Agent"], "OpenAI 核心研究成员、知名技术博客 Lil'Log 作者",
          rss_url="https://lilianweng.github.io/index.xml", entities=["OpenAI"], priority=93),
    _acct("BorisMPower", "Boris Power", "researcher", "OpenAI", ["Applied Research", "Enterprise Agent"], "OpenAI 应用研究负责人",
          entities=["OpenAI"], priority=90),
    _acct("tulseedoshi", "Tulsee Doshi", "researcher", "Google DeepMind", ["Gemini", "Model Product"], "Google DeepMind Gemini 模型产品高级总监",
          entities=["Google", "DeepMind", "Gemini"], priority=91),
    _acct("denny_zhou", "Denny Zhou (周登勇)", "researcher", "Meta TBD Lab", ["Reasoning", "Chain-of-Thought"], "Meta TBD Lab 核心研究员（前 Google DeepMind 推理团队创始人）",
          entities=["Meta"], priority=91),
    _acct("soumithchintala", "Soumith Chintala", "researcher", "Thinking Machines", ["PyTorch", "OpenSource", "Systems"], "Thinking Machines 核心成员、PyTorch 联合创始人",
          priority=93),
    _acct("cHHillee", "Horace He", "researcher", "Thinking Machines", ["GPU Kernels", "Inference", "PyTorch"], "Thinking Machines 研究员（前 PyTorch 性能与编译优化核心作者）",
          priority=90),
    _acct("fchollet", "François Chollet", "researcher", "ARC Prize / Ndea", ["ARC-AGI", "Keras", "Reasoning"], "Keras 与 ARC-AGI 基准创建者、Ndea 联合创始人",
          priority=93),
    _acct("_akhaliq", "AK", "researcher", "Hugging Face", ["Papers", "Open-Weight", "Demos"], "Hugging Face / Gradio ML 负责人，全网最快前沿论文与开源模型雷达",
          entities=["Hugging Face"], priority=94),
    _acct("scaling01", "Scaling01", "researcher", "Epoch AI", ["Benchmarks", "LisanBench", "Evals"], "Epoch AI 研究员，高频发布新模型第一手独立盲测与跑分",
          priority=91),
    _acct("Trinkle23897", "Jiayi Weng (翁家翌)", "researcher", "OpenAI", ["RLHF", "Post-Training", "Reasoning"], "OpenAI 后训练与强化学习核心研究员、开源强化学习框架天授作者",
          rest_id="2593208798", entities=["OpenAI", "GPT"], priority=93),
    _acct("danintheory", "Dan Roberts", "researcher", "OpenAI", ["Math Reasoning", "Scaling Theory", "OpenAI"], "OpenAI 数学推理与深度学习理论研究负责人，《The Principles of Deep Learning Theory》作者",
          rest_id="45825798", entities=["OpenAI", "GPT"], priority=91),
    _acct("RyanGreenblatt", "Ryan Greenblatt", "researcher", "Redwood Research", ["AI Control", "ARC-AGI", "Evals"], "Redwood Research 首席科学家，前沿推理评测、ARC-AGI 与 AI 安全控制核心研究者",
          rest_id="1705245484628226048", priority=90),
    _acct("ngundotra", "Noah Gundotra", "researcher", "SpaceXSI / xAI", ["Grok", "Evals", "Reasoning"], "SpaceXSI / xAI 研究员，负责 Grok 模型工程软件评测与推理能力验证",
          rest_id="2316628692", entities=["xAI", "Grok"], priority=89),

    # === 4. 独立开发者及开源作者 (developer) ===
    _acct("simonw", "Simon Willison", "developer", "Datasette", ["LLM Tools", "AI Coding", "Eval"], "Django 联合创始人，全球最活跃的 LLM 工具一手实测与工程拆解者",
          bsky_actor="simonwillison.net", rss_url="https://simonwillison.net/atom/everything/", priority=98),
    _acct("ggerganov", "Georgi Gerganov", "developer", "ggml.ai", ["llama.cpp", "GGUF", "Local LLM"], "llama.cpp 与 whisper.cpp 作者，端侧推理生态奠基者",
          github_repo="ggml-org/llama.cpp", entities=["llama.cpp"], priority=94),
    _acct("danielhanchen", "Daniel Han", "developer", "Unsloth AI", ["Unsloth", "Fine-Tuning", "Quantization"], "Unsloth 联合创始人，高效微调与动态量化量化修复一线发布",
          github_repo="unslothai/unsloth", entities=["Unsloth"], priority=91),
    _acct("swyx", "swyx (Shawn Wang)", "developer", "Latent Space", ["AI Engineer", "Agent", "Infra"], "AI Engineer 峰会与 Latent Space 创始人",
          rss_url="https://www.latent.space/feed", priority=93),
    _acct("paulgauthier", "Paul Gauthier", "developer", "Aider", ["AI Coding", "CLI Agent", "Benchmark"], "Aider 终端编程助手作者，维护多模型编程实战排行榜",
          priority=89),
    _acct("HamelHusain", "Hamel Husain", "developer", "Parlance Labs", ["Evals", "Fine-Tuning", "Production AI"], "一线企业级 AI 评测（Evals）与工程落地专家",
          bsky_actor="hamel.bsky.social", priority=89),
    _acct("eugeneyan", "Eugene Yan", "developer", "Applied ML", ["RecSys", "LLM Systems", "Agent"], "知名实战派 AI 系统工程作者",
          bsky_actor="eugeneyan.com", priority=88),
    _acct("chipro", "Chip Huyen", "developer", "AI Engineering", ["AI Engineering", "LLMOps"], "《AI Engineering》作者，生产级机器学习系统专家",
          priority=89),
    _acct("levelsio", "Pieter Levels", "developer", "Indie Maker", ["Indie AI", "Startup", "AI Coding"], "知名独立开发者，AI 应用商业化变现风向标",
          priority=86),
    _acct("mckaywrigley", "McKay Wrigley", "developer", "Takeoff", ["AI Coding", "Cursor", "Agent"], "AI 编程工作流与实战教程活跃开发者",
          entities=["Cursor"], priority=86),
    _acct("goodside", "Riley Goodside", "developer", "Prompt Engineering", ["Prompting", "Jailbreak", "Eval"], "最早期的专业提示词工程师之一，擅长模型边界测试",
          priority=87),
    _acct("bcherny", "Boris Cherny", "developer", "Anthropic", ["Claude Code", "AI Coding"], "Claude Code 核心创建者与工程负责人",
          entities=["Anthropic", "Claude", "Claude Code"], priority=94),
    _acct("addyosmani", "Addy Osmani", "developer", "Anthropic", ["Claude Code", "Agent Engineering", "DX"], "Anthropic Claude Code 核心成员（前 Google Chrome 工程总监），高频输出 Agent 工程方法论",
          entities=["Anthropic", "Claude", "Claude Code"], priority=95),
    _acct("dsp_", "David Soria Parra", "developer", "Anthropic", ["MCP", "Claude", "Tool Use"], "Anthropic 技术成员、MCP 模型上下文协议联合创建者",
          entities=["Anthropic", "MCP"], priority=90),
    _acct("romainhuet", "Romain Huet", "developer", "OpenAI", ["OpenAI API", "Agents SDK", "Demos"], "OpenAI 开发者体验负责人 (Head of DX)，每次 API 与工具更新均第一时间发实操演示",
          entities=["OpenAI", "GPT", "Codex"], priority=95),
    _acct("trq212", "Thariq", "developer", "OpenAI", ["AI Coding", "Prompting", "Agents"], "OpenAI 工程师（前 Anthropic Claude Code 核心开发），高频分享防垃圾代码提示词与实战",
          entities=["OpenAI", "Claude Code"], priority=95),
    _acct("_catwu", "Cat Wu", "developer", "OpenAI", ["AI Product", "Coding Agent"], "OpenAI 核心产品负责人（前 Anthropic Claude Code 产品经理）",
          entities=["OpenAI", "Claude Code"], priority=93),
    _acct("nickaturley", "Nick Turley", "developer", "OpenAI", ["ChatGPT", "Product Rollout"], "OpenAI ChatGPT 产品负责人，实时播报新功能上线动态",
          entities=["OpenAI", "GPT"], priority=93),
    _acct("embirico", "Alexander Embiricos", "developer", "OpenAI", ["Codex", "Coding Agent"], "OpenAI Codex 核心产品负责人",
          entities=["OpenAI", "Codex"], priority=93),
    _acct("stevenheidel", "Steven Heidel", "developer", "OpenAI", ["OpenAI API", "SDK"], "OpenAI API 平台技术负责人",
          entities=["OpenAI"], priority=91),
    _acct("DynamicWebPaige", "Paige Bailey", "developer", "Google DeepMind", ["Gemini API", "DevRel", "Code Demos"], "Google DeepMind AI 开发者关系工程负责人，日更代码示例与工具实测",
          entities=["Google", "DeepMind", "Gemini"], priority=92),
    _acct("rakyll", "Jaana Dogan", "developer", "Google", ["Distributed Systems", "Coding Agents"], "Google 首席工程师，高频分享大模型系统与 AI 编程工程实践复盘",
          entities=["Google", "Gemini"], priority=91),
    _acct("theo", "Theo - t3.gg", "developer", "t3.chat", ["AI Coding", "Benchmarks", "Web Dev"], "t3.chat CEO，高频发布新模型编程实战横评与开发者工具观察",
          priority=92),
    _acct("mitsuhiko", "Armin Ronacher", "developer", "Flask / Rye", ["Agent Coding", "Python", "Engineering"], "Flask 与 Jinja 作者，深度剖析 AI 编程工作流与工程边界",
          rss_url="https://lucumr.pocoo.org/feed.atom", priority=90),
    _acct("yetone", "yetone", "developer", "avante.nvim / Alma", ["OpenSource", "AI Client", "AI Coding"], "avante.nvim、openai-translator 与 Alma 开源作者",
          github_repo="yetone/avante.nvim", priority=90),
    _acct("HiTw93", "Tw93", "developer", "Pake / MiaoYan", ["OpenSource", "Mac Tools", "AI Workflow"], "Pake 与妙言开源作者，高频分享一线 AI 编程工具链实践",
          priority=89),
    _acct("poteto", "Lauren Tan (poteto)", "developer", "xAI / Grok", ["Grok", "Prompting", "AI Engineering"], "xAI 核心工程师（前 Meta / Netflix 技术负责人），高频分享 Grok 前沿能力实测与高阶提示词",
          rest_id="2832427459", entities=["xAI", "Grok"], priority=92),
    _acct("NielsRogge", "Niels Rogge", "developer", "Hugging Face", ["Transformers", "Multimodal", "Open-Weight"], "Hugging Face Transformers 核心工程师，第一时间集成与拆解开源视觉/多模态大模型",
          rest_id="133818617", entities=["Hugging Face"], priority=89),

    # === 5. AI 资讯与测评博主 (blogger) ===
    _acct("emollick", "Ethan Mollick", "blogger", "Wharton", ["Enterprise AI", "Agent", "Productivity"], "沃顿商学院教授，One Useful Thing 作者，新模型深度应用场景首测",
          bsky_actor="emollick.bsky.social", rss_url="https://www.oneusefulthing.org/feed", priority=95),
    _acct("rohanpaul_ai", "Rohan Paul", "blogger", "AI Research Digest", ["Papers", "Engineering", "Tutorials"], "高产 AI 论文速读与推理工程重点提炼博主",
          priority=90),
    _acct("dair_ai", "Elvis Saravia (DAIR.AI)", "blogger", "DAIR.AI", ["Papers", "Agent", "Prompting"], "每周顶级 AI 论文整理与 Agent 教程作者",
          priority=90),
    _acct("smol_ai", "AINews (smol.ai)", "blogger", "Latent Space", ["Daily Recap", "X/Discord Digest"], "每日汇总全球 AI 开发者社区、X 与 Discord 核心技术讨论",
          rss_url="https://news.smol.ai/rss.xml", priority=93),
    _acct("OfficialLoganK", "Logan Kilpatrick", "blogger", "Google AI Studio", ["AI Studio", "Gemini", "API"], "Google AI Studio 产品负责人（前 OpenAI 开发者关系负责人）",
          entities=["Google", "Gemini"], priority=92),
    _acct("bindureddy", "Bindu Reddy", "blogger", "Abacus.AI", ["Open-Weight", "Benchmarks", "Industry"], "Abacus.AI CEO，高频点评开源/闭源大模型竞赛",
          priority=86),
    _acct("deedydas", "Deedy Das", "blogger", "Menlo Ventures", ["Benchmarks", "Startups", "AI Coding"], "硅谷 AI 产品实测、算力账本与行业数据深度拆解",
          priority=88),
    _acct("thedecoder_ai", "The Decoder", "blogger", "The Decoder", ["News", "Research", "Product"], "专注大模型研究与产品更新的专业科技媒体",
          x_handle="", rss_url="https://the-decoder.com/feed/", priority=88),
    _acct("tldrai", "TLDR AI", "blogger", "TLDR", ["Daily Brief", "Product", "Research"], "极简高信噪比海外 AI 每日精选",
          rss_url="https://tldr.tech/api/rss/ai", priority=87),
    _acct("Scobleizer", "Robert Scoble", "blogger", "Tech Scout", ["X Lists", "Startups", "AI Demos"], "硅谷高活跃度 AI 产品与发布会追踪观察者",
          priority=83),
    _acct("testingcatalog", "TestingCatalog", "blogger", "TestingCatalog", ["Feature Leaks", "ChatGPT", "Gemini", "Claude"], "第一时间挖掘并实测 ChatGPT、Claude、Gemini 前端灰度与未官宣新功能",
          priority=92),
    _acct("rowancheung", "Rowan Cheung", "blogger", "The Rundown AI", ["Breaking AI", "Product Demos"], "The Rundown AI 创始人，高频汇总全球 AI 新品发布与一手演示",
          priority=90),
    _acct("GergelyOrosz", "Gergely Orosz", "blogger", "The Pragmatic Engineer", ["Software Engineering", "AI Coding", "Industry"], "The Pragmatic Engineer 作者，全球软件工程与 AI 编程工具链最具影响力的深度观察者",
          rest_id="30192824", priority=92),

    # === 6. 投资人与行业分析师 (investor) ===
    _acct("eladgil", "Elad Gil", "investor", "Gil Capital", ["AI Market", "Funding", "Infra"], "硅谷顶级 AI 独立投资人（早期投资 Perplexity、Character、Harvey 等）",
          priority=89),
    _acct("saranormous", "Sarah Guo", "investor", "Conviction", ["Startups", "No Priors", "Agent"], "Conviction 创始人、No Priors AI 播客联合主持人",
          priority=88),
    _acct("martin_casado", "Martin Casado", "investor", "a16z", ["Infra", "Economics", "OpenSource"], "a16z 基础设施合伙人，深入分析 AI 算力经济与开源商业壁垒",
          priority=88),
    _acct("SemiAnalysis_", "SemiAnalysis (Dylan Patel)", "investor", "SemiAnalysis", ["GPU", "Chip", "Datacenter"], "全球半导体、AI 芯片供应链、数据中心功耗与训练集群权威研究机构",
          entities=["NVIDIA"], priority=94),
    _acct("natfriedman", "Nat Friedman", "investor", "NFDG", ["Infra", "AI Coding", "Science"], "前 GitHub CEO，活跃的 AI 基础设施与科学计算投资人",
          priority=88),
    _acct("benedictevans", "Benedict Evans", "investor", "Independent Analyst", ["Macro", "Platform Shift", "Enterprise"], "全球科技宏观战略与 AI 平台周期独立分析师",
          x_handle="", rss_url="https://www.ben-evans.com/benedictevans?format=rss", priority=86),

    # === 7. 中文 AI 创作者与深度媒体 (cn_creator) ===
    _acct("dotey", "宝玉", "cn_creator", "独立创作者", ["Prompting", "Translation", "Insights"], "高质量海外一手 AI 访谈精译、提示词工程与实战洞察",
          priority=93),
    _acct("op7418", "歸藏 (guizang.ai)", "cn_creator", "独立创作者", ["Product", "Design", "Multimodal"], "第一时间实测全球最新 AI 产品、多模态视觉与编程工具",
          priority=93),
    _acct("oran_ge", "Orange AI", "cn_creator", "独立开发者", ["Indie AI", "Agent", "Product"], "中文独立开发者与 AI 出海产品实战分享",
          priority=88),
    _acct("vista8", "向阳乔木", "cn_creator", "独立创作者", ["AI Tools", "Workflow", "Coding"], "实用 AI 工具流、提示词与编程提效分享",
          priority=87),
    _acct("jiqizhixin", "机器之心", "cn_creator", "机器之心", ["Research", "Industry", "CN AI"], "中文专业 AI 技术与产业深度报道",
          rss_url="https://www.jiqizhixin.com/rss", priority=92),
    _acct("QbitAI", "量子位", "cn_creator", "量子位", ["News", "Models", "Startups"], "中文大模型、具身智能与创业快讯追踪",
          x_handle="", priority=90),
    _acct("sspai_com", "少数派 AI", "cn_creator", "少数派", ["Workflow", "Review", "Tools"], "面向效率工具用户的深度 AI 实测与工作流指南",
          rss_url="https://sspai.com/feed", priority=85),
    _acct("Gorden_Sun", "Gorden Sun", "cn_creator", "AI 资讯日报", ["Daily AI", "Curation", "Insights"], "连续日更 3 年的高纯度中文 AI 资讯主理人，专注精选海外一手动态",
          priority=93),
    _acct("xiaohu", "小互 (xiaohu.ai)", "cn_creator", "xiaohu.ai", ["AI News", "Product Demos", "Overseas AI"], "中文区高活跃度海外 AI 新品首发播报与实测博主",
          priority=93),
    _acct("localhost_4173", "低空飞行", "cn_creator", "独立开发者", ["AI Coding", "Benchmarks", "Agent"], "中文区高热度大模型横向实测与 AI 编程一线开发者",
          rest_id="974517717200875529", priority=90),
    _acct("CuiMao", "CuiMao", "cn_creator", "独立开发者", ["AI Coding", "WebGPU", "Demos"], "中文区高互动 AI 编程与全栈 3D/WebGPU 生成式实战创作者",
          rest_id="1558317849508122629", priority=89),
    _acct("nexttokentv", "Next Token｜词元之外", "cn_creator", "Next Token", ["Founders", "Podcast", "CN AI"], "中文 AI 创业者、研究员与投资人深度对话播客栏目",
          rest_id="2118986277957877760", priority=87),
]


_DEPRECATED_BSKY_ACTORS = frozenset({
    "ollama.com",
    "vllm.ai",
    "ylecun.bsky.social",
    "mervenoyan.bsky.social",
    "omarsar0.bsky.social",
})


def seed_monitored_accounts(db: Session) -> int:
    """Idempotently seed built-in monitored accounts without overwriting admin customizations."""
    existing = {row.handle.lower(): row for row in db.scalars(select(MonitoredAccount)).all()}
    added = 0
    updated = False
    for spec in INITIAL_MONITORED_ACCOUNTS:
        key = spec["handle"].lower()
        if key not in existing:
            db.add(MonitoredAccount(**spec))
            added += 1
        else:
            acct = existing[key]
            # Backfill newly enriched non-empty connectors if previously blank,
            # and migrate known stale/404 default x_handle values when uncustomized.
            if (
                acct.x_handle
                and acct.x_handle.lower() == spec["handle"].lower()
                and acct.x_handle != spec.get("x_handle", "")
            ):
                acct.x_handle = spec.get("x_handle", "")
                if isinstance(acct.connector_state_json, dict) and "fx" in acct.connector_state_json:
                    next_state = dict(acct.connector_state_json)
                    next_state.pop("fx", None)
                    acct.connector_state_json = next_state
                updated = True
            elif not acct.x_handle and spec.get("x_handle"):
                acct.x_handle = spec["x_handle"]
                updated = True
            if acct.bsky_actor and acct.bsky_actor.strip().lower() in _DEPRECATED_BSKY_ACTORS:
                acct.bsky_actor = spec.get("bsky_actor", "")
                if isinstance(acct.connector_state_json, dict) and "bsky" in acct.connector_state_json:
                    next_state = dict(acct.connector_state_json)
                    next_state.pop("bsky", None)
                    acct.connector_state_json = next_state
                updated = True
            elif not acct.bsky_actor and spec.get("bsky_actor"):
                acct.bsky_actor = spec["bsky_actor"]
                updated = True
            if not acct.rss_url and spec.get("rss_url"):
                acct.rss_url = spec["rss_url"]
                updated = True
            if not acct.github_repo and spec.get("github_repo"):
                acct.github_repo = spec["github_repo"]
                updated = True
            if not acct.entity_aliases and spec.get("entity_aliases"):
                acct.entity_aliases = spec["entity_aliases"]
                updated = True
            if not acct.bio and spec.get("bio"):
                acct.bio = spec["bio"]
                updated = True
            if not acct.domain_tags and spec.get("domain_tags"):
                acct.domain_tags = spec["domain_tags"]
                updated = True
            if not acct.organization and spec.get("organization"):
                acct.organization = spec["organization"]
                updated = True
            if acct.priority <= 75 and spec["priority"] > acct.priority:
                acct.priority = spec["priority"]
                acct.poll_interval_minutes = spec["poll_interval_minutes"]
                if acct.role == "blogger" and spec.get("role") and spec["role"] != "blogger":
                    acct.role = spec["role"]
                if acct.display_name.lower() in (acct.handle.lower(), "tibo") and spec.get("display_name"):
                    acct.display_name = spec["display_name"]
                updated = True
            spec_fx = ((spec.get("connector_state_json") or {}).get("fx") or {})
            spec_rest_id = str(spec_fx.get("rest_id") or "").strip()
            if spec_rest_id:
                cur_state = dict(acct.connector_state_json) if isinstance(acct.connector_state_json, dict) else {}
                cur_fx = dict(cur_state.get("fx")) if isinstance(cur_state.get("fx"), dict) else {}
                if not str(cur_fx.get("rest_id") or "").strip():
                    cur_fx["rest_id"] = spec_rest_id
                    cur_fx.setdefault("schema_ver", 2)
                    cur_state["fx"] = cur_fx
                    acct.connector_state_json = cur_state
                    updated = True
            # Unlock accounts previously trapped in long 404/500 backoffs or pinned to media-only mode
            if isinstance(acct.connector_state_json, dict) and isinstance(acct.connector_state_json.get("fx"), dict):
                fx_sub = dict(acct.connector_state_json["fx"])
                changed_fx = False
                if fx_sub.get("schema_ver") != 2:
                    fx_sub.pop("backoff_until", None)
                    fx_sub.pop("fail_streak", None)
                    fx_sub["schema_ver"] = 2
                    changed_fx = True
                if fx_sub.get("preferred_mode") == "media":
                    fx_sub.pop("preferred_mode", None)
                    fx_sub.pop("mode_set_at", None)
                    changed_fx = True
                if changed_fx:
                    next_state = dict(acct.connector_state_json)
                    next_state["fx"] = fx_sub
                    acct.connector_state_json = next_state
                    updated = True
    if added or updated:
        db.commit()
    return added
