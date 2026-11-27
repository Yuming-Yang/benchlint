import json


class GetItem:
    @staticmethod
    def invoke(data, item_id):
        items = data["items"]
        if item_id not in items:
            return "Error: item not found"
        return json.dumps(items[item_id])

    @staticmethod
    def get_info():
        return {"type": "function", "function": {"name": "get_item", "parameters": {}}}
