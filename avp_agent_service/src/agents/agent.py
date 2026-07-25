# # Copyright 2025 Google LLC
# #
# # Licensed under the Apache License, Version 2.0 (the "License");
# # you may not use this file except in compliance with the License.
# # You may obtain a copy of the License at
# #
# #     http://www.apache.org/licenses/LICENSE-2.0
# #
# # Unless required by applicable law or agreed to in writing, software
# # distributed under the License is distributed on an "AS IS" BASIS,
# # WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# # See the License for the specific language governing permissions and
# # limitations under the License.

# # --- Full example code demonstrating LlmAgent with Tools vs. Output Schema ---
# import json # Needed for pretty printing dicts
# import asyncio 
# import os
# import logging
# import logging.config

# # 配置日志系统
# from src.utils.logger import setup_logger
# logger = setup_logger("avp_agent_service")
# logger.info("Agent module loaded...")
# from google.adk.agents import LlmAgent
# from google.adk.runners import Runner
# from google.adk.sessions import InMemorySessionService
# from google.genai import types
# from pydantic import BaseModel, Field
# from src.tools.get_capital_tool import get_capital_city
# from src.agents.mix_project_agent import mix_project_agent
# # --- 1. Define Constants ---
# APP_NAME = "avp_agent_service"  # Changed to match root agent
# USER_ID = "test_user_456"
# SESSION_ID_TOOL_AGENT = "session_tool_agent_xyz"
# SESSION_ID_SCHEMA_AGENT = "session_schema_agent_xyz"
# MODEL_NAME = "gemini-2.5-flash"

# # --- 2. Define Schemas ---

# # Input schema used by both agents
# class CountryInput(BaseModel):
#     country: str = Field(description="The country to get information about.")

# # Output schema ONLY for the second agent
# class CapitalInfoOutput(BaseModel):
#     capital: str = Field(description="The capital city of the country.")
#     # Note: Population is illustrative; the LLM will infer or estimate this
#     # as it cannot use tools when output_schema is set.
#     population_estimate: str = Field(description="An estimated population of the capital city.")


# # --- 4. Configure Agents ---

# # Agent 1: Uses a tool and output_key
# capital_agent_with_tool = LlmAgent(
#     model=MODEL_NAME,
#     name="capital_agent_tool",
#     description="Retrieves the capital city using a specific tool.",
#     instruction="""You are a helpful agent that provides the capital city of a country using a tool.
# The user will provide the country name in a JSON format like {"country": "country_name"}.
# 1. Extract the country name.
# 2. Use the `get_capital_city` tool to find the capital.
# 3. Respond clearly to the user, stating the capital city found by the tool.
# """,
#     tools=[get_capital_city],
#     input_schema=CountryInput,
#     output_key="capital_tool_result", # Store final text response
# )

# # Agent 2: Uses tools instead of output_schema (for agent transfer compatibility)
# structured_info_agent_schema = LlmAgent(
#     model=MODEL_NAME,
#     name="structured_info_agent_schema",
#     description="Provides capital and estimated population in a specific JSON format.",
#     instruction=f"""You are an agent that provides country information.
# The user will provide the country name in a JSON format like {{"country": "country_name"}}.
# Respond with a JSON object containing the capital city and estimated population.
# Use your knowledge to determine the capital and estimate the population.
# """,
#     tools=[],  # No tools needed for this agent
#     input_schema=CountryInput,
#     # output_schema=CapitalInfoOutput,  # Removed to allow agent transfer
#     output_key="structured_info_result", # Store final JSON response
# )

# # --- Root Agent Definition (for ADK compatibility) ---
# # ADK looks for root_agent in agents.agent.root_agent
# # This creates a relationship between root_agent and capital_agent_with_tool

# # Import root agent components
# try:
#     from .root_agent import root_agent as imported_root_agent, root_runner, root_session_service
#     from .agent import capital_agent_with_tool, structured_info_agent_schema
#     from .mix_project_agent import mix_project_agent
#     from src.session.session_service import root_session_service
#     # Use the imported root_agent as the main root_agent
#     root_agent = imported_root_agent
# except Exception as e:
#     logging.warning(f"Failed to import root agent: {e}")
#     root_agent = None

# # --- Export Agents for FastAPI Integration ---
# def get_agents():
#     """Return all configured agents and runners"""
#     return {
#         "root_agent": root_agent,
#         "capital_agent_with_tool": capital_agent_with_tool,
#         "structured_info_agent_schema": structured_info_agent_schema,
#         "mix_project_agent": mix_project_agent,
#         "session_service": root_session_service
#     }

# def get_agent_by_name(agent_name: str):
#     """Get a specific agent by name"""
#     agents = get_agents()
#     return agents.get(agent_name)

# def get_root_agent():
#     """Get the root agent specifically"""
#     return root_agent
