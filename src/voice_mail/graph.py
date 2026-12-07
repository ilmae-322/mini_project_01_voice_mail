"""워크플로우 그래프 조립

START → process_audio → sync_contacts → critique_draft ─(route_after_critique)─┬→ send_email → END
                                              ▲                                └→ refine_draft
                                              └──────────────────────────────────────┘
"""

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from voice_mail import nodes
from voice_mail.edges import route_after_critique
from voice_mail.state import VoiceMailState


def build_graph(checkpointer: BaseCheckpointSaver | None = None) -> CompiledStateGraph:
    builder = StateGraph(VoiceMailState)

    builder.add_node("process_audio", nodes.process_audio)
    builder.add_node("sync_contacts", nodes.sync_contacts)
    builder.add_node("critique_draft", nodes.critique_draft)
    builder.add_node("refine_draft", nodes.refine_draft)
    builder.add_node("send_email", nodes.send_email)

    builder.add_edge(START, "process_audio")
    builder.add_edge("process_audio", "sync_contacts")
    builder.add_edge("sync_contacts", "critique_draft")
    builder.add_conditional_edges(
        "critique_draft",
        route_after_critique,
        {"send_email": "send_email", "refine_draft": "refine_draft"},
    )
    builder.add_edge("refine_draft", "critique_draft")
    builder.add_edge("send_email", END)

    return builder.compile(checkpointer=checkpointer)
