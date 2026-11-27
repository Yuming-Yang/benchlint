class ShopTools:
    @is_tool(ToolType.READ)
    def get_item(self, item_id: str) -> str:
        return ""

    @is_tool(ToolType.WRITE)
    def buy_item(self, user_id: str, item_id: str) -> str:
        return ""

    @is_tool(ToolType.GENERIC)
    def transfer_to_human_agents(self, summary: str) -> str:
        return ""
