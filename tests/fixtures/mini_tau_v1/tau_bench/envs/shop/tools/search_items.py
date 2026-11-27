import json


class SearchItems:
    @staticmethod
    def invoke(data, color):
        results = []
        for item in data["items"].values():
            if item["color"] == color:
                copy = {k: v for k, v in item.items() if k != "stock"}
                copy["match"] = True
                results.append(copy)
        return json.dumps(results)

    @staticmethod
    def get_info():
        return {"type": "function", "function": {"name": "search_items", "parameters": {}}}
