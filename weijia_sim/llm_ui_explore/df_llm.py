import os
import pandas as pd
from huggingface_hub import InferenceClient
from dotenv import load_dotenv
import requests
from huggingface_hub import InferenceClient
load_dotenv()
API_TOKEN = os.getenv("HF_TOKEN")  # put your token in env var HF_TOKEN
MODEL_ID = "meta-llama/Meta-Llama-3-8B-Instruct"

client = InferenceClient(MODEL_ID, api_key=API_TOKEN)

def ask_csv(question: str, csv_path: str, n_rows: int = 20) -> str:
    # 1. Load local data
    df = pd.read_csv(csv_path)

    # 2. Take a sample (don’t send huge tables to the model)
    sample = df.head(n_rows)

    # 3. Turn the sample into a markdown table string
    table_text = sample.to_markdown(index=False)

    # 4. Build chat messages
    messages = [
        {
            "role": "system",
            "content": (
                "You are a data analyst. Answer questions based ONLY on the table "
                "provided by the user. If the answer isn't in the table, say you "
                "don't know instead of guessing."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Here is a sample of my dataset:\n\n{table_text}\n\n"
                f"Question: {question}"
            ),
        },
    ]

    # 5. Call the LLM
    result = client.chat_completion(
        messages,
        max_tokens=300,
        temperature=0.2,
    )

    return result.choices[0].message.content

if __name__ == "__main__":
    answer = ask_csv(
        "how many ROWS in total in the table?",
        r"D:\pllm\monitor_conv_1.csv"
    )
    print(answer)
