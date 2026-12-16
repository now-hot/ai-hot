import openai from "@lobehub/icons-static-svg/icons/openai.svg";
import anthropic from "@lobehub/icons-static-svg/icons/anthropic.svg";
import claude from "@lobehub/icons-static-svg/icons/claude-color.svg";
import codex from "@lobehub/icons-static-svg/icons/codex-color.svg";
import gemini from "@lobehub/icons-static-svg/icons/gemini-color.svg";
import google from "@lobehub/icons-static-svg/icons/google-color.svg";
import huggingface from "@lobehub/icons-static-svg/icons/huggingface-color.svg";
import nvidia from "@lobehub/icons-static-svg/icons/nvidia-color.svg";
import deepmind from "@lobehub/icons-static-svg/icons/deepmind-color.svg";
import langchain from "@lobehub/icons-static-svg/icons/langchain-color.svg";
import meta from "@lobehub/icons-static-svg/icons/meta-color.svg";
import qwen from "@lobehub/icons-static-svg/icons/qwen-color.svg";
import microsoft from "@lobehub/icons-static-svg/icons/microsoft-color.svg";
import mcp from "@lobehub/icons-static-svg/icons/mcp.svg";
import alibaba from "@lobehub/icons-static-svg/icons/alibaba-color.svg";
import moonshot from "@lobehub/icons-static-svg/icons/moonshot.svg";
import minimax from "@lobehub/icons-static-svg/icons/minimax-color.svg";
import opencode from "@lobehub/icons-static-svg/icons/opencode.svg";
import deepseek from "@lobehub/icons-static-svg/icons/deepseek-color.svg";
import dify from "@lobehub/icons-static-svg/icons/dify-color.svg";
import cursor from "@lobehub/icons-static-svg/icons/cursor.svg";
import unsloth from "@lobehub/icons-static-svg/icons/unsloth-color.svg";
import openhands from "@lobehub/icons-static-svg/icons/openhands-color.svg";
import ollama from "@lobehub/icons-static-svg/icons/ollama.svg";
import github from "@lobehub/icons-static-svg/icons/github.svg";
import grok from "@lobehub/icons-static-svg/icons/grok.svg";
import xai from "@lobehub/icons-static-svg/icons/xai.svg";
import kimi from "@lobehub/icons-static-svg/icons/kimi-color.svg";
import mistral from "@lobehub/icons-static-svg/icons/mistral-color.svg";
import perplexity from "@lobehub/icons-static-svg/icons/perplexity-color.svg";
import bytedance from "@lobehub/icons-static-svg/icons/bytedance-color.svg";
import openrouter from "@lobehub/icons-static-svg/icons/openrouter.svg";
import morph from "@lobehub/icons-static-svg/icons/morph-color.svg";
import liquid from "@lobehub/icons-static-svg/icons/liquid.svg";
import zhipu from "@lobehub/icons-static-svg/icons/zhipu-color.svg";
import doubao from "@lobehub/icons-static-svg/icons/doubao-color.svg";
import hunyuan from "@lobehub/icons-static-svg/icons/hunyuan-color.svg";
import tencent from "@lobehub/icons-static-svg/icons/tencent-color.svg";
import amazon from "@lobehub/icons-static-svg/icons/aws-color.svg";
import reflection from "@lobehub/icons-static-svg/icons/reflection-color.svg";
import baidu from "@lobehub/icons-static-svg/icons/baidu-color.svg";

export const logos: Record<string, { src: string }> = {
  morph, liquid, liquidai: liquid, zhipu, glm: zhipu, "豆包": doubao, "混元": hunyuan,
  tencent, amazon, reflection, "文心": baidu, nova: amazon,
  openai, codex, claude, anthropic, gemini, google, huggingface, nvidia, deepmind, langchain,
  qwen, microsoft, mcp, alibaba, moonshot, minimax, opencode, deepseek, dify, cursor, unsloth,
  openhands, ollama, github, grok, xai, kimi, mistral, perplexity, bytedance, openrouter,
  claudecode: claude, gpt: openai, llama: meta, meta, metaai: meta, googledeepmind: deepmind,
};

export function modelBrand(name: string, organization: string) {
  if (/^nemotron/i.test(name)) return "nvidia";
  if (/^phi\b/i.test(name)) return "microsoft";
  const brand = name.toLowerCase().match(/^(claude|gpt|gemini|qwen|deepseek|grok|kimi|llama|minimax|mistral|gemma|glm|nova|豆包|混元|文心)/)?.[0];
  return brand === "gemma" ? "google" : brand ?? organization.toLowerCase().replace(/[ ._-]/g, "");
}
