import requests

# 你的配置
API_KEY = "sk-snfhubk4381BX4oAn9RiFIfls2AAZBiiUHLhKjkhvAvjEX8W"
BASE_URL = "https://bmc-llm-relay.bluemediagroup.cn"

# 核心调用代码
def chat_with_api():
    # 接口地址
    url = f"{BASE_URL}/v1/chat/completions"
    
    # 请求头
    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json"
    }
    
    # 提问内容（你可以随便改这里的文字）
    prompt = "请帮我解释一下什么是机器学习"
    
    # 请求参数
    data = {
        "model": "DeepSeek-R1",
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.7
    }

    # 发送请求
    response = requests.post(url, headers=headers, json=data)
    result = response.json()
    
    # 打印AI的回答
    print("AI回答：")
    print(result["choices"][0]["message"]["content"])

# 运行
if __name__ == "__main__":
    chat_with_api()