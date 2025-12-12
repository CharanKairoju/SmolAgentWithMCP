import os
import shutil
import yaml
import importlib.resources
from dotenv import load_dotenv
from mcp import StdioServerParameters
from smolagents import LiteLLMModel, ToolCallingAgent
from smolagents.tools import ToolCollection
from contextlib import AsyncExitStack
import asyncio

load_dotenv()
BRAVE_API_KEY = os.getenv("BRAVE_API_KEY")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY") or None

if not BRAVE_API_KEY:
    raise RuntimeError("BRAVE_API_KEY not set in .env")

SYSTEM_PROMPT_TEMPLATE = """
You are a helpful assistant that can use tools to answer questions.
Available tools:
{%- for tool in tools.values() %}
- {{tool.name}}: {{tool.description}}
  Inputs: {{tool.inputs}}
  Returns: {{tool.output_type}}
{%- endfor %}
"""

class SmolAgentWithMCP:
    def __init__(self, server_params_list):
        self._exit_stack = AsyncExitStack()
        self.tool_collections = []
        all_tools = []
        for params in server_params_list:
            try:
                tc = self._exit_stack.enter_context(ToolCollection.from_mcp(params, trust_remote_code=True))
                self.tool_collections.append(tc)
                all_tools.extend(tc.tools)
                print(f"✅ Loaded tools from {params.command}")
            except Exception as e:
                print(f"❌ Failed to load tools from {params.command}: {e}")

        prompt_templates = yaml.safe_load(importlib.resources.files("smolagents.prompts").joinpath("toolcalling_agent.yaml").read_text())
        prompt_templates["system_prompt"] = SYSTEM_PROMPT_TEMPLATE

        self.agent = ToolCallingAgent(tools=all_tools, model=LiteLLMModel(model_id="gpt-4o-mini"), prompt_templates=prompt_templates)

    def run(self):
        print("🤖 Agent ready. Type a query or 'exit' to quit.")
        asyncio.run(self._run_async())

    async def _run_async(self):
        async with self._exit_stack:
            while (q := input("\n[You] ").strip()) not in ("exit", "quit"):
                try:
                    print("\n[Agent]")
                    self.agent.memory.steps.append(TaskStep(task=q))
                    step_number = len(self.agent.memory.steps)
                    while (final_answer := self.agent.step(ActionStep(step_number=step_number))) is None:
                        self.agent.memory.steps.append(final_answer)
                        step_number += 1
                    print(final_answer)
                except Exception as e:
                    print(f"[Error] {e}")

def main():
    server_list = [
        StdioServerParameters(command=shutil.which("npx"), args=["-y", "@modelcontextprotocol/server-brave-search"], env={**os.environ, "BRAVE_API_KEY": BRAVE_API_KEY}),
        StdioServerParameters(command="uv", args=["--directory", "/your-path-to-mcp/crawl4ai-mcp", "run", "main.py"], transportType="stdio")
    ]
    SmolAgentWithMCP(server_list).run()

if __name__ == "__main__":
    main()