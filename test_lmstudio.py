from openai import OpenAI

client = OpenAI(base_url="http://localhost:1234/v1", api_key="lm-studio")
models = client.models.list()
print("Loaded models:", [m.id for m in models.data])

model = models.data[0].id
response = client.chat.completions.create(
    model=model,
    messages=[{"role": "user", "content": "用廣東話講一句 hello"}],
)
print(response.choices[0].message.content)
