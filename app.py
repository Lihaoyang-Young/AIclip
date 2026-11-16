"""成员 3 负责 Streamlit 界面与任务交互。"""

import streamlit as st

from core.workflow import PRESET_ID, load_workflow


def main() -> None:
    st.title("校园 Vlog 智能剪辑")
    st.selectbox("预置工作流", [load_workflow(PRESET_ID).name])
    st.info("当前为项目骨架，生成流程接入中。")


if __name__ == "__main__":
    main()
