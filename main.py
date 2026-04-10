from poke_env.player import Player
from poke_env.player.battle_order import BattleOrder
from poke_env.ps_client.account_configuration import AccountConfiguration
from poke_env import ShowdownServerConfiguration
from dotenv import load_dotenv
from openai import OpenAI
import json
import time
import logging, os, asyncio



#load_dotenv()
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
#username and password of the showdown account you want the bot to use.
bot_username=''
bot_password=''

#your account name
my_account_username=''
#logging.basicConfig(level=logging.INFO)  

def format_boosts(boosts: dict) -> str:
    stats_names={
        "atk": "Attack",
        "def": "Defense",
        "spa": "Special Attack",
        "spd": "Special Defense",
        "spe": "Speed",
        "accuracy": "Accuracy",
        "evasion": "Evasion"
    }

    boost_lines = []
    for stat, value in boosts.items():
        if value !=0:
            stat_name = stats_names.get(stat, stat)
            boost_lines.append(f"{stat_name}: {value:+d}")
    if not boost_lines:
        return "No current stat boosts."
    return "Stat Boosts:\n- " + "\n- ".join(boost_lines)
   
def get_move_history_summary(battle, turns=3):
    lines = []
    # Get the last `turns` observations (skip turn 0, which is team preview)
    obs_keys = sorted(k for k in battle.observations.keys() if k > 0)
    for turn in obs_keys[-turns:]:
        obs = battle.observations[turn]
        for event in obs.events:
            # Look for move events
            if len(event) > 1 and event[1] == "move":
                user = event[2] if len(event) > 2 else "Unknown"
                move = event[3] if len(event) > 3 else "Unknown"
                lines.append(f"Turn {turn}: {user} used {move}")
    if not lines:
        return "No move history available."
    return "Recent Moves:\n" + "\n".join(lines)
def summarize_battle(battle):        
    #active pokemon
    if "side" not in battle.last_request:
        return "Battle state not fully initialized yet. No move decision can be made."
    active_pokemon = battle.active_pokemon
    active_summary = f""" Your Active Pokemon:
    Species: {active_pokemon.species}
    HP: (as a percentage) {active_pokemon.current_hp}/{active_pokemon.max_hp}
    Status: {active_pokemon.status or "Healthy"}
    Item: {active_pokemon.item or "None"}
    Ability: {active_pokemon.ability or "Unknown"}
    Moves: {[move.id for move in battle.available_moves]}
    """
    #full team summary
    team_lines = []
    for p in battle.last_request["side"]["pokemon"]:
        name = p["ident"].split(":")[-1].strip()
        hp = p["condition"]
        is_active = "(Active)" if p["active"] else ""
        moves = ", ".join(p["moves"])
        item = p.get("item", "None")
        ability = p.get("ability", "Unknown")
        team_lines.append(f"-{name}{is_active} | HP: {hp} | Moves: {moves} | Item: {item} | Ability: {ability}")
    team_summary = "Your Team:\n" + "\n".join(team_lines)
    #opponent active pokemon
    opponent = battle.opponent_active_pokemon
    opponent_summary = f"""Opponent's Active Pokemon:
    - Species: {opponent.species}
    - HP: (as a percentage) {opponent.current_hp}/{opponent.max_hp}
    - Status: {opponent.status or "Healthy"}
    - Item: {opponent.item or "None"}
    - Ability: {opponent.ability or "Unknown"}
    """

    #effects and field conditions
    effects_summary = f"""Field Effects:
    - Weather: {battle.weather or "None"}
    - Opponent side conditions: {", ".join(str(cond) for cond in battle.opponent_side_conditions.keys()) or "None"}
    - Your side conditions: {", ".join(str(cond) for cond in battle.side_conditions.keys()) or "None"}
    - Your Field Effects: {", ".join(str(field) for field in battle.fields) or "None"}
    """
    #stat boosts
    boosts_summary = format_boosts(battle.active_pokemon.boosts)
    opponent_boosts_summary = format_boosts(battle.opponent_active_pokemon.boosts)
    #last turn moves 
    """
    last_turn_summary = ""
    if battle.move_history:
        user_moves = [f"{m[0].species} used {m[1].id}" for m in battle.move_history[battle.player_role]]
        opp_moves = [f"{m[0].species} used {m[1].id}" for m in battle.move_history[battle.opponent_role]]
        last_turn_summary = f"Last Turn Moves:\n"
        if user_moves:
            last_turn_summary += "You: " + ", ".join(user_moves) + "\n"
        if opp_moves:
            last_turn_summary += "Opponent: " + ", ".join(opp_moves) + "\n"  """
    last_turn_summary = get_move_history_summary(battle)
    summary = f"""Turn {battle.turn}
    {active_summary}
    {team_summary}
    {opponent_summary}
    {effects_summary}
    {last_turn_summary}
    Your Stat Boosts:
    {boosts_summary}
    Opponent's Stat Boosts:
    {opponent_boosts_summary}
    """
    return summary.strip()



def get_gpt_move(prompt: str) -> str:
    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {"role": "user", "content": prompt}],
            temperature=0.2
    )
    full_text = response.choices[0].message.content.strip()

    decision_line = ""
    for line in full_text.splitlines():
        if line.lower().startswith("Decision:"):
            decision_line = line[len("Decision:"):].strip()
            break
    if not decision_line:
        decision_line = full_text.splitlines()[-1].strip()
    return full_text, decision_line

def dummy_brain(battle, last_action=None):
 
    type_matchup_note = (
    "Helpful Type Reminders:\n"
    "- Ghost is immune to Normal and Fighting.\n"
    "- Normal and Fighting are immune to Ghost.\n"
    "- Ground is immune to Electric.\n"
    "- Flying is immune to Ground. Unless the opponent has been grounded.\n"
    "- Water beats Fire, Fire beats Grass, Grass beats Water.\n"
    "- Rock is strong against Flying, Fire, Ice, and Bug.\n"
    "- Dark is strong against Ghost and Psychic.\n"
    "- These are not all type matchups, but some common ones to consider.\n"
    "- Avoid using ineffective moves — always consider type resistances and immunities."
    )
    turn_behavior_note = ""
    if last_action == "switch":
        turn_behavior_note = "You switched your active Pokémon last turn. Avoid switching again unless absolutely necessary."
    else:
        turn_behavior_note = "You can switch or attack freely based on what is most strategic. Don't switch your pokemon if you already switched last turn. Make the best decision now and avoid losing momentum through redundant switches."
    summary = summarize_battle(battle)
    extra_info = f"""
    You are a strategic Pokemon Showdown Player. Smarter than the in game Pokemon AI Your task is to consider all the information available in the summary 
    and choose the best move or action for the given situation. Consider type matchups, stat boosts, team composition, and momentum. Make Smart, calculated decisions. Outsmart your opponent. You should generally avoid switching too often, it wastes turns and loses momentum. Remember, that if you manually switch, you cannot attack that turn and give your opponent a free turn. 
    
    {turn_behavior_note}

    {type_matchup_note}
    Provide 1 or 2 sentences to explain your reasoning. Then, on a new line, respond with "Decision:" followed by the move or action you would like to take.
    """

    prompt = f"{extra_info}\n\n{summary}"

    full_text, gpt_move_name = get_gpt_move(prompt)
    print("GPT Reasoning:", full_text)
    print("GPT Move:", gpt_move_name)
    print("__________________________________________________")
    for move in battle.available_moves:
        if move.id == gpt_move_name or move.id.lower() in gpt_move_name.lower():
            return move
    return None

class dummyGymLeader(Player):
    def __init__(self,battle_format=None, **kwargs):
        if battle_format:
            super().__init__(battle_format=battle_format, **kwargs)
        else:
            super().__init__(**kwargs)
        self.last_action = None
    def choose_move(self, battle):
        start = time.time()
        
        while "side" not in battle.last_request:
            if time.time() - start > 3:
                print("Timeout waiting for battle to intialize. Using Random Move.")
                return self.choose_random_move(battle)
            time.sleep(0.1)
        
        if battle.available_switches and not battle.available_moves:
            switch_choice = suggest_best_switch(battle)
            self.last_action = "switch"
            return BattleOrder(switch_choice)
        move = dummy_brain(battle, self.last_action)
        if isinstance(move, BattleOrder) and move.order_type == "switch":
            self.last_action = "switch"
        else:
            self.last_action = "move"
        if move:
            return BattleOrder(move)
        else:
            return self.choose_random_move(battle)

def suggest_best_switch(battle):
    opponent_boosts_summary = format_boosts(battle.opponent_active_pokemon.boosts)
    prompt = f"""
    You are a strategic Pokemon Showdown Player. One of your pokemon just fainted,
    and you need to choose one of your remaining pokemon to switch in.

    Your options are: 
    {', '.join(pokemon.species for pokemon in battle.available_switches)}

    The opponent's active pokemon is: {battle.opponent_active_pokemon.species}
    Type: {battle.opponent_active_pokemon.types}
    HP: {battle.opponent_active_pokemon.current_hp}/{battle.opponent_active_pokemon.max_hp}
    Status: {battle.opponent_active_pokemon.status or "Healthy"}
    Opponents Active Boosts: {opponent_boosts_summary}

    Field Effects:
    - Weather: {battle.weather or "None"}
    - Opponent side conditions: {", ".join(str(cond) for cond in battle.opponent_side_conditions.keys()) or "None"}
    - Your side conditions: {", ".join(str(cond) for cond in battle.side_conditions.keys()) or "None"}

    Choose the best available switch for this situation. Respond on a new line with: "Decision: Switch to [Pokemon Name]
    """

    full_text, decision = get_gpt_move(prompt)
    print("GPT Switch:", full_text)

    for pokemon in battle.available_switches:
        if pokemon.species.lower() in decision.lower():
            return pokemon
    return battle.available_switches[0]  # Fallback to random switch if no match found

async def main():
    print("Starting the battle...")
    # Create a player instance with dummy credentials
    account = AccountConfiguration(username, password)

    bot = dummyGymLeader(
        battle_format="gen5randombattle",
        account_configuration=account,
        server_configuration=ShowdownServerConfiguration,
        max_concurrent_battles=1
    )
    
    print("Waiting for battles...")
    await bot.accept_challenges(my_account_username, 1)
    print("Battle Finished!")


if __name__ == "__main__":
    asyncio.run(main())
