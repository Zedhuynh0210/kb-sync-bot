# ask.py - hỏi OptiBot qua Gemini + File Search
import sys
from google.genai import types
from uploader import client, get_or_create_store

MODEL = "gemini-3.5-flash-lite"

SYSTEM_PROMPT = """You are OptiBot, the customer-support bot for OptiSigns.com.
• Tone: helpful, factual, concise.
• Only answer using the uploaded docs.
• Max 5 bullet points; else link to the doc.
• Cite up to 3 "Article URL:" lines per reply."""


def ask(question: str) -> None:
    store = get_or_create_store()
    response = client.models.generate_content(
        model=MODEL,
        contents=question,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=[types.Tool(file_search=types.FileSearch(
                file_search_store_names=[store.name]
            ))],
        ),
    )
    print(f"Q: {question}\n")
    print(response.text)

    # In các nguồn mà File Search đã truy xuất (display_name = URL bài viết)
    meta = response.candidates[0].grounding_metadata
    if meta and meta.grounding_chunks:
        sources = {c.retrieved_context.title for c in meta.grounding_chunks if c.retrieved_context}
        print("\nRetrieved sources:")
        for s in sources:
            print(" -", s)


if __name__ == "__main__":
    ask(" ".join(sys.argv[1:]) or "How do I add a YouTube video?")