class Calculate:
    @staticmethod
    def invoke(data, expression):
        return str(round(eval(expression), 2))

    @staticmethod
    def get_info():
        return {"type": "function", "function": {"name": "calculate", "parameters": {}}}
