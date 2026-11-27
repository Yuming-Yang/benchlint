class BuyItem:
    @staticmethod
    def invoke(data, user_id, item_id):
        users, items = data["users"], data["items"]
        item = [i for i in items.values() if i["id"] == item_id][0]
        item["stock"] -= 1
        users[user_id]["orders"].append(item_id)
        return "ok"

    @staticmethod
    def get_info():
        return {"type": "function", "function": {"name": "buy_item", "parameters": {}}}
