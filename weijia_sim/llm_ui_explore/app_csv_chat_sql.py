import os
import tempfile
import duckdb
import pandas as pd
import streamlit as st
import math

from df_llm import client  # your existing HF InferenceClient


# ---------- LLM helpers ----------

def generate_sql_from_question(schema_markdown: str, question: str) -> str:
    """
    Ask the LLM to generate a single DuckDB SQL query for table `bigdata`.
    """
    system_prompt = f"""
You are an expert DuckDB SQL assistant.

You have exactly ONE table: bigdata.

Here is the table schema (DuckDB DESCRIBE output in markdown):

{schema_markdown}

Write a SINGLE DuckDB SQL query that best answers the user's question.
Rules:
- Query ONLY from table bigdata.
- Use simple SELECT ... FROM bigdata ... syntax.
- If aggregation is needed, use GROUP BY.
- Do NOT create or drop tables.
- Do NOT use backticks or code fences.
- Output ONLY the SQL query, nothing else.
    """.strip()

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": question},
    ]

    resp = client.chat_completion(
        messages,
        max_tokens=256,
        temperature=0.1,
    )

    sql = resp.choices[0].message.content.strip()

    # In case model wrapped it in ```sql ... ```
    if sql.lower().startswith("```"):
        sql = sql.strip("`").strip()
        if sql.lower().startswith("sql"):
            sql = sql[3:].strip()

    return sql


def explain_sql_result(question: str, sql: str, result_df: pd.DataFrame) -> str:
    """
    Ask the LLM to explain the query result in natural language.
    """
    max_rows = 50
    limited_df = result_df.head(max_rows)
    table_md = limited_df.to_markdown(index=False)

    system_prompt = """
You are a helpful data analyst.
You will receive:
- the user's original question
- the SQL query that was run
- the first rows of the query result as a markdown table

Explain the answer in clear, concise language.
If the result table is empty, explain that no data matched the question.
""".strip()

    user_content = f"""
User question:
{question}

SQL that was executed:
{sql}

Query result (first {len(limited_df)} rows):
{table_md}
""".strip()

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_content},
    ]

    resp = client.chat_completion(
        messages,
        max_tokens=400,
        temperature=0.3,
    )

    return resp.choices[0].message.content


# ---------- Streamlit app ----------

def main():
    st.set_page_config(page_title="Ask your CSV (DuckDB + LLM)", layout="wide")
    st.title("📊 ChatGPT-style: Ask your CSV (DuckDB + LLM + Plotting)")

    st.markdown(
        """
Upload a CSV, then ask questions in natural language.

**Pipeline:**
1. CSV is loaded into DuckDB as table `bigdata`
2. LLM generates a DuckDB SQL query from your question
3. DuckDB executes the SQL
4. LLM explains the result in plain language
5. (Optional) You can plot the query result
"""
    )

    uploaded = st.file_uploader("📂 Upload a CSV file", type=["csv"])

    if uploaded is None:
        st.info("Please upload a CSV to begin.")
        return

    # Save uploaded file to a temporary path so DuckDB can read it
    with tempfile.NamedTemporaryFile(delete=False, suffix=".csv") as tmp:
        tmp.write(uploaded.getvalue())
        tmp_path = tmp.name

    # Create DuckDB connection and load table
    con = duckdb.connect(database=":memory:")
    con.execute("CREATE TABLE bigdata AS SELECT * FROM read_csv_auto(?)", [tmp_path])

    # Show basic info
    st.subheader("Dataset preview")
    preview_df = con.sql("SELECT * FROM bigdata LIMIT 50").df()
    st.dataframe(preview_df)

    # Show schema
    schema_df = con.sql("DESCRIBE bigdata").df()
    st.subheader("Schema (DESCRIBE bigdata)")
    st.dataframe(schema_df)

    schema_md = schema_df.to_markdown(index=False)

    st.markdown("---")
    st.subheader("❓ Ask a question about this dataset")

    default_q = "What are the top 5 values of some important numeric column, sorted descending?"
    question = st.text_area("Your question:", value=default_q, height=100)

    if st.button("Ask CSV (generate SQL + answer)"):
        if not question.strip():
            st.warning("Please enter a question.")
            return

        # 1) Generate SQL from question
        with st.spinner("🔧 LLM is generating SQL..."):
            try:
                sql = generate_sql_from_question(schema_md, question)
            except Exception as e:
                st.error(f"Error while generating SQL with LLM: {e}")
                return

        st.markdown("#### 🧾 Generated SQL")
        st.code(sql, language="sql")

        # 2) Execute SQL in DuckDB
        with st.spinner("🗄️ Running SQL in DuckDB..."):
            try:
                result_df = con.sql(sql).df()
            except Exception as e:
                st.error("Error when executing the SQL in DuckDB:")
                st.exception(e)
                return

        st.markdown("#### 📄 Query Result (first 50 rows)")
        st.dataframe(result_df.head(50))

        # 3) Ask LLM to explain the result
        with st.spinner("🧠 LLM is explaining the result..."):
            try:
                explanation = explain_sql_result(question, sql, result_df)
            except Exception as e:
                st.error(f"Error while asking LLM to explain result: {e}")
                return

        st.markdown("#### 🧠 Explanation")
        st.write(explanation)

        # 4) 📈 Optional plotting pane
        # 4) 📈 Optional plotting pane
        st.markdown("---")
        st.subheader("📈 Plot this result (optional)")

        if result_df.empty:
            st.info("Query result is empty, nothing to plot.")
            return

        enable_plot = st.checkbox("Enable plotting for this result", value=True)

        if enable_plot:
            cols = list(result_df.columns)

            # pick X from any column
            x_col = st.selectbox("X axis column", cols)

            # numeric columns for Y
            numeric_cols = list(result_df.select_dtypes(include=["number"]).columns)
            if not numeric_cols:
                st.warning("No numeric columns available for Y axis.")
                return

            # try to avoid using the same column for X and Y
            y_options = [c for c in numeric_cols if c != x_col] or numeric_cols
            y_default = y_options[0]
            y_col = st.selectbox("Y axis column (numeric)", y_options, index=y_options.index(y_default))

            chart_type = st.selectbox(
                "Chart type",
                ["Line", "Bar", "Scatter"],
            )

            plot_df = result_df[[x_col, y_col]].dropna()

            if plot_df.empty:
                st.warning("No data to plot after dropping NaNs.")
                return

            # special handling when there's only one numeric column
            # and user chose that numeric col also as X
            use_index_for_x = (x_col == y_col) and (len(numeric_cols) == 1)

            if use_index_for_x:
                # treat row number as X, numeric column as Y
                plot_df = plot_df.reset_index(drop=True)
                plot_df["__row__"] = plot_df.index
                x_to_use = "__row__"
                y_to_use = y_col
            else:
                x_to_use = x_col
                y_to_use = y_col

            if chart_type == "Line":
                st.line_chart(data=plot_df, x=x_to_use, y=y_to_use)
            elif chart_type == "Bar":
                st.bar_chart(data=plot_df, x=x_to_use, y=y_to_use)
            else:  # Scatter
                try:
                    import altair as alt

                    chart = (
                        alt.Chart(plot_df)
                        .mark_circle(size=60)
                        .encode(
                            x=x_to_use,
                            y=y_to_use,
                            tooltip=list(plot_df.columns),
                        )
                        .interactive()
                    )
                    st.altair_chart(chart, use_container_width=True)
                except Exception as e:
                    st.error(
                        "Scatter plot requires altair. "
                        "Install with `pip install altair` if not already installed."
                    )
                    st.exception(e)



if __name__ == "__main__":
    main()
