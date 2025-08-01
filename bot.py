import discord
import os
import toml
import subprocess
from dotenv import load_dotenv
import requests
import asyncio
import zipfile
import shutil
import difflib
import math
from datetime import datetime
import traceback
import json
import re
import logging
import copy

# --- SCRIPT VERSION ---
SCRIPT_VERSION = "4.1.1-release"

# --- LOGGING SETUP ---
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("bot.log"),
        logging.StreamHandler()
    ]
)

# --- LOAD CONFIGURATION FROM FILE ---
try:
    config = toml.load("config.toml")
    TOKEN = config['Bot']['Discord_Token']
    ADMIN_ROLE = config['Bot']['Admin_Role_Name']
    
    BEAMMP_SERVER_DIR = config['Server']['BeamMP_Server_Directory']
    BEAMMP_SERVER_EXE = config['Server']['BeamMP_Server_Executable']
    SERVER_ADDRESS = config['Server']['Server_Address']
    
    ALLOWED_MAPS = config['Mods']['Default_Maps']
    ALLOWED_DOMAINS = config['Mods']['Allowed_Upload_Domains']
    
    SERVER_CONFIG_FILE = "ServerConfig.toml"
    MODS_FOLDER = os.path.join(BEAMMP_SERVER_DIR, "Resources", "Client")
    BASEGAME_LEVEL_DATA_FOLDER = os.path.join(".", "basegame_leveldata")
    TEMP_THUMBNAIL_FOLDER = os.path.join(".", "temp_thumbnails")
except (FileNotFoundError, KeyError) as e:
    logging.critical(f"CRITICAL: Could not load configuration from config.toml. Please ensure the file exists and is correctly filled out. Error: {e}")
    exit()

# --- DISCORD CLIENT SETUP ---
intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)

# --- HELPER FUNCTIONS ---

def is_server_running():
    """Checks if the BeamMP server process is running."""
    try:
        subprocess.check_output(f'tasklist /FI "IMAGENAME eq {BEAMMP_SERVER_EXE}" 2>nul | find /I /N "{BEAMMP_SERVER_EXE}" >nul', shell=True)
        return True
    except subprocess.CalledProcessError:
        return False

def stop_server():
    """Stops the BeamMP server."""
    if not is_server_running(): return False
    subprocess.run(f"taskkill /f /im {BEAMMP_SERVER_EXE}", check=True, shell=True)
    return True

def start_server():
    """Starts the BeamMP server."""
    if is_server_running(): return False
    server_exe_path = os.path.join(BEAMMP_SERVER_DIR, BEAMMP_SERVER_EXE)
    subprocess.Popen(server_exe_path, cwd=BEAMMP_SERVER_DIR)
    return True

def get_mod_details(file_path):
    """
    Safely reads a zip or zip.disabled file and determines its type and internal name.
    """
    is_disabled = file_path.lower().endswith('.zip.disabled')
    temp_copy_path = ""
    path_to_read = file_path
    base_name = os.path.basename(file_path).split('.zip')[0]
    details = {'type': 'other', 'name': base_name}

    try:
        if is_disabled:
            temp_copy_path = file_path + ".tmp.zip"
            shutil.copy2(file_path, temp_copy_path)
            path_to_read = temp_copy_path

        with zipfile.ZipFile(path_to_read, 'r') as zip_ref:
            info_json_path = None
            map_name_from_levels = None
            vehicle_name_from_vehicles = None
            type_from_json = None

            for member in zip_ref.namelist():
                if os.path.basename(member.lower()) == 'info.json' and not info_json_path:
                    info_json_path = member
                
                parts = member.replace('\\', '/').split('/')
                if len(parts) > 1:
                    if parts[0].lower() == 'levels' and not map_name_from_levels:
                        map_name_from_levels = parts[1]
                    elif parts[0].lower() == 'vehicles' and not vehicle_name_from_vehicles:
                        vehicle_name_from_vehicles = parts[1]

            if info_json_path:
                try:
                    with zip_ref.open(info_json_path) as info_file:
                        info_text = info_file.read().decode('utf-8', errors='ignore')
                        info_text = re.sub(r'//.*', '', info_text)
                        info_text = re.sub(r',\s*([}\]])', r'\1', info_text)
                        info_data = json.loads(info_text)
                        
                        if "AutomationVersion" in info_data:
                            type_from_json = 'automation'
                        elif "resource_category_id" in info_data:
                            category = info_data["resource_category_id"]
                            if category == 9: type_from_json = 'map'
                            elif category == 3: type_from_json = 'vehicle'
                            else: type_from_json = 'other'
                except (json.JSONDecodeError, KeyError):
                     pass

            if type_from_json:
                details['type'] = type_from_json
            else:
                if map_name_from_levels:
                    details['type'] = 'map'
                elif vehicle_name_from_vehicles:
                    details['type'] = 'vehicle'

            if details['type'] == 'map' and map_name_from_levels:
                details['name'] = map_name_from_levels
            elif details['type'] in ['vehicle', 'automation'] and vehicle_name_from_vehicles:
                details['name'] = vehicle_name_from_vehicles
        
        return details

    except (zipfile.BadZipFile, FileNotFoundError, PermissionError) as e:
        logging.error(f"Error reading mod details for {file_path}: {e}")
        return {'type': 'error', 'name': base_name}
    finally:
        if temp_copy_path and os.path.exists(temp_copy_path):
            os.remove(temp_copy_path)

def get_all_mod_details_with_status():
    """Gets a dictionary of all mods with their status and type."""
    all_details = {}
    os.makedirs(MODS_FOLDER, exist_ok=True)
    for filename in os.listdir(MODS_FOLDER):
        filepath = os.path.join(MODS_FOLDER, filename)
        if os.path.isfile(filepath) and (filename.lower().endswith('.zip') or filename.lower().endswith('.zip.disabled')):
            mod_name = filename.split('.zip')[0]
            status = 'enabled' if filename.lower().endswith('.zip') else 'disabled'
            details = get_mod_details(filepath)
            if details:
                details['status'] = status
                all_details[mod_name] = details
    return all_details

def get_mods_list():
    """Gets a dictionary of all mods and their status."""
    mods = {}
    os.makedirs(MODS_FOLDER, exist_ok=True)
    for filename in os.listdir(MODS_FOLDER):
        if filename.lower().endswith('.zip'):
            mods[filename[:-4]] = 'enabled'
        elif filename.lower().endswith('.zip.disabled'):
            mods[filename[:-13]] = 'disabled'
    return mods

def get_mod_thumbnail(zip_path, mod_name):
    """Extracts a thumbnail from a zip file if it exists by searching the whole archive."""
    try:
        with zipfile.ZipFile(zip_path, 'r') as zip_ref:
            for file_path in zip_ref.namelist():
                filename = os.path.basename(file_path)
                if filename.lower() in ['default.png', 'icon.jpg']:
                    ext = os.path.splitext(filename)[1]
                    extracted_path = os.path.join(TEMP_THUMBNAIL_FOLDER, f"{mod_name}{ext}")
                    with zip_ref.open(file_path) as source, open(extracted_path, 'wb') as target:
                        shutil.copyfileobj(source, target)
                    return extracted_path
    except (zipfile.BadZipFile, KeyError):
        return None
    return None

def sanitize_filename(header_value, fallback_url):
    """Robustly extracts a filename from a Content-Disposition header."""
    if not header_value:
        return os.path.basename(fallback_url).split('?')[0]
    
    match = re.search(r"filename\*=UTF-8''([\w\-.%]+)", header_value, re.IGNORECASE)
    if match:
        from urllib.parse import unquote
        return unquote(match.group(1))
    
    match = re.search(r'filename="([^"]+)"', header_value, re.IGNORECASE)
    if match:
        return match.group(1)
        
    return os.path.basename(fallback_url).split('?')[0]


async def show_mod_info(channel, mod_name):
    """A helper function to find and display information for a specific mod."""
    all_mods = get_mods_list()
    mod_status = all_mods.get(mod_name)
    
    if not mod_status:
        await channel.send(f"❌ Could not find the file for mod `{mod_name}`.")
        return

    filename = f"{mod_name}.zip" if mod_status == 'enabled' else f"{mod_name}.zip.disabled"
    filepath = os.path.join(MODS_FOLDER, filename)

    try:
        file_size_mb = os.path.getsize(filepath) / (1024 * 1024)
        mod_date = datetime.fromtimestamp(os.path.getmtime(filepath)).strftime('%Y-%m-%d %H:%M:%S')
        
        mod_details = get_mod_details(filepath)
        mod_type = mod_details['type'].capitalize() if mod_details else "Unknown"

        embed = discord.Embed(title=f"Mod Info: `{mod_name}`", color=discord.Color.blue())
        embed.add_field(name="Status", value="🟢 Enabled" if mod_status == 'enabled' else "🔴 Disabled", inline=True)
        embed.add_field(name="Type", value=mod_type, inline=True)
        embed.add_field(name="File Size", value=f"{file_size_mb:.2f} MB", inline=True)
        embed.add_field(name="Date Added", value=mod_date, inline=False)

        thumbnail_path = get_mod_thumbnail(filepath, mod_name)
        thumbnail_file = None
        if thumbnail_path:
            thumbnail_file = discord.File(thumbnail_path, filename=os.path.basename(thumbnail_path))
            embed.set_image(url=f"attachment://{os.path.basename(thumbnail_path)}")
        
        await channel.send(embed=embed, file=thumbnail_file)

    except FileNotFoundError:
        await channel.send(f"❌ Could not find the file for mod `{mod_name}`.")
    except Exception as e:
        await channel.send(f"❌ An error occurred while getting mod info.")
        logging.error(f"Error in show_mod_info: {e}")


# --- UI VIEWS FOR BUTTONS ---

class RestartView(discord.ui.View):
    def __init__(self, author):
        super().__init__(timeout=60)
        self.author = author
        self.message = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author.id:
            await interaction.response.send_message("You are not authorized to use this button.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Restart Now", style=discord.ButtonStyle.danger)
    async def restart_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(content="Restarting the server now...", view=None)
        stop_server()
        await asyncio.sleep(3)
        start_server()
        await asyncio.sleep(4)
        if is_server_running():
            await interaction.followup.send("✅ Server has been restarted and should be **Online**.", ephemeral=True)
        else:
            await interaction.followup.send("❌ Server failed to restart. Please check the console.", ephemeral=True)
        self.stop()

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.grey)
    async def cancel_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(content="✅ Mod action complete. The server was **not** restarted.", view=None)
        self.stop()
    
    async def on_timeout(self):
        try:
            if self.message:
                await self.message.edit(content="✅ Mod action complete. The restart prompt has expired.", view=None)
        except discord.NotFound:
            pass

class MapChangeView(discord.ui.View):
    def __init__(self, author, requested_map):
        super().__init__(timeout=60)
        self.author = author
        self.requested_map = requested_map
        self.message = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author.id:
            await interaction.response.send_message("You are not authorized to use this button.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Confirm", style=discord.ButtonStyle.danger)
    async def confirm_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(content=f"Request confirmed! Changing map to **{self.requested_map}**...", view=None)
        
        log_message = await interaction.followup.send("Starting map change process...", ephemeral=True)
        log_content = []

        try:
            log_content.append("Managing map mod files...")
            await log_message.edit(content="\n".join(log_content))
            os.makedirs(MODS_FOLDER, exist_ok=True)
            for filename in os.listdir(MODS_FOLDER):
                filepath = os.path.join(MODS_FOLDER, filename)
                if not os.path.isfile(filepath): continue
                
                mod_details = get_mod_details(filepath)
                if mod_details and mod_details['type'] == 'map':
                    mod_name = mod_details['name']
                    if not mod_name: continue

                    if mod_name == self.requested_map:
                        if filename.lower().endswith('.zip.disabled'):
                            new_path = os.path.join(MODS_FOLDER, f"{mod_name}.zip")
                            os.rename(filepath, new_path)
                            log_content.append(f"Enabled map mod: `{mod_name}`")
                            await log_message.edit(content="\n".join(log_content))
                    else:
                        if filename.lower().endswith('.zip'):
                            new_path = os.path.join(MODS_FOLDER, f"{mod_name}.zip.disabled")
                            os.rename(filepath, new_path)
                            log_content.append(f"Disabled old map mod: `{mod_name}`")
                            await log_message.edit(content="\n".join(log_content))
        except Exception as e:
            log_content.append(f"An error occurred while managing map files: {e}")
            await log_message.edit(content="\n".join(log_content))
            self.stop()
            return

        try:
            if stop_server(): log_content.append("Server stopped.")
            else: log_content.append("Server was not running. Continuing...")
            await log_message.edit(content="\n".join(log_content))
        except Exception as e: log_content.append(f"Error stopping server: {e}"); await log_message.edit(content="\n".join(log_content))

        try:
            config_path = os.path.join(BEAMMP_SERVER_DIR, SERVER_CONFIG_FILE)
            with open(config_path, 'r') as f: config_data = toml.load(f)
            config_data['General']['Map'] = f"/levels/{self.requested_map}/info.json"
            with open(config_path, 'w') as f: toml.dump(config_data, f)
            log_content.append("Map configuration updated.")
            await log_message.edit(content="\n".join(log_content))
            
            if start_server():
                log_content.append(f"Server is restarting with the new map...")
                await log_message.edit(content="\n".join(log_content))
                await asyncio.sleep(4)
                if is_server_running(): log_content.append("✅ Server has been restarted and should be **Online**.")
                else: log_content.append("❌ Server failed to restart. Please check the console.")
            else: log_content.append("Server was already running, changes will apply on next restart.")
            await log_message.edit(content="\n".join(log_content))
        except Exception as e: log_content.append(f"An error occurred: {e}"); await log_message.edit(content="\n".join(log_content))

        self.stop()

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.grey)
    async def cancel_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(content="🗺️ Map change canceled.", view=None)
        self.stop()
    
    async def on_timeout(self):
        try:
            if self.message: await self.message.edit(content="🗺️ Map change prompt has expired.", view=None)
        except discord.NotFound:
            pass

class ReplaceModView(discord.ui.View):
    def __init__(self, author, temp_path, dest_path, filename):
        super().__init__(timeout=60)
        self.author = author
        self.temp_path = temp_path
        self.dest_path = dest_path
        self.filename = filename
        self.message = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author.id:
            await interaction.response.send_message("You are not authorized to use this button.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Replace", style=discord.ButtonStyle.danger)
    async def replace_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        shutil.move(self.temp_path, self.dest_path)
        await interaction.response.defer()
        view = RestartView(author=self.author)
        prompt_message = await interaction.followup.send(
            f"✅ Replaced existing mod with `{self.filename}`.\n\nA server restart is required. Would you like to restart now?",
            view=view
        )
        view.message = prompt_message
        await self.message.delete()
        self.stop()

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.grey)
    async def cancel_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        os.remove(self.temp_path)
        await interaction.response.defer()
        await self.message.edit(content=f"❌ Upload of `{self.filename}` canceled. The existing mod was kept.", view=None)
        self.stop()

    async def on_timeout(self):
        try:
            if os.path.exists(self.temp_path): os.remove(self.temp_path)
            if self.message: await self.message.edit(content="❌ Mod replacement prompt has expired. The upload was canceled.", view=None)
        except discord.NotFound:
            pass

class SuggestMapView(discord.ui.View):
    def __init__(self, author, suggested_map):
        super().__init__(timeout=30)
        self.author = author
        self.suggested_map = suggested_map
        self.message = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author.id:
            await interaction.response.send_message("You are not authorized to use this button.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Yes", style=discord.ButtonStyle.success)
    async def yes_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        view = MapChangeView(author=self.author, requested_map=self.suggested_map)
        prompt_message = await interaction.followup.send(
            f"⚠️ **Warning:** Changing the map to `{self.suggested_map}` will restart the server and kick all connected players. Are you sure?",
            view=view
        )
        view.message = prompt_message
        await self.message.delete()
        self.stop()

    @discord.ui.button(label="No", style=discord.ButtonStyle.grey)
    async def no_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        await self.message.edit(content="Ok, map change canceled.", view=None)
        self.stop()

    async def on_timeout(self):
        try:
            if self.message:
                await self.message.edit(content="Map suggestion expired.", view=None)
        except discord.NotFound:
            pass

class SuggestModInfoView(discord.ui.View):
    def __init__(self, author, suggested_mod):
        super().__init__(timeout=30)
        self.author = author
        self.suggested_mod = suggested_mod
        self.message = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author.id:
            await interaction.response.send_message("You are not authorized to use this button.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Yes", style=discord.ButtonStyle.success)
    async def yes_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        await self.message.delete()
        await show_mod_info(interaction.channel, self.suggested_mod)
        self.stop()

    @discord.ui.button(label="No", style=discord.ButtonStyle.grey)
    async def no_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        await self.message.edit(content="Ok, command canceled.", view=None)
        self.stop()

    async def on_timeout(self):
        try:
            if self.message:
                await self.message.edit(content="Mod info suggestion expired.", view=None)
        except discord.NotFound:
            pass

class ModListView(discord.ui.View):
    def __init__(self, author, initial_mods, title):
        super().__init__(timeout=300)
        self.author = author
        self.initial_mods = initial_mods
        self.staged_mods = copy.deepcopy(initial_mods) # Use deepcopy to prevent modification issues
        self.all_mod_names = sorted(initial_mods.keys(), key=str.lower) # Case-insensitive sort
        self.title = title
        self.page = 0
        self.items_per_page = 19
        self.total_pages = math.ceil(len(self.all_mod_names) / self.items_per_page)
        self.update_view()

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author.id:
            await interaction.response.send_message("You are not authorized to use this button.", ephemeral=True)
            return False
        return True

    def update_view(self):
        self.clear_items()
        
        start_index = self.page * self.items_per_page
        end_index = start_index + self.items_per_page
        mods_on_page = self.all_mod_names[start_index:end_index]

        for mod_name in mods_on_page:
            is_enabled = self.staged_mods[mod_name]['status'] == 'enabled'
            style = discord.ButtonStyle.success if is_enabled else discord.ButtonStyle.secondary
            label = f"  {mod_name}" if is_enabled else f"🔴 {mod_name}"
            
            button = discord.ui.Button(label=label, style=style, custom_id=f"modtoggle_{mod_name}")
            button.callback = self.mod_button_callback
            self.add_item(button)

        prev_button = discord.ui.Button(label="◀️ Prev", style=discord.ButtonStyle.blurple, custom_id="nav_prev", disabled=(self.page == 0))
        page_label = discord.ui.Button(label=f"Page {self.page + 1}/{self.total_pages}", style=discord.ButtonStyle.grey, disabled=True)
        next_button = discord.ui.Button(label="Next ▶️", style=discord.ButtonStyle.blurple, custom_id="nav_next", disabled=(self.page + 1 >= self.total_pages))
        
        add_mod_button = discord.ui.Button(label="Add Mod...", style=discord.ButtonStyle.primary, custom_id="action_add")
        apply_button = discord.ui.Button(label="Apply Changes", style=discord.ButtonStyle.success, custom_id="action_apply")
        cancel_button = discord.ui.Button(label="Cancel", style=discord.ButtonStyle.danger, custom_id="action_cancel")

        prev_button.callback = self.nav_button_callback
        next_button.callback = self.nav_button_callback
        add_mod_button.callback = self.add_mod_button_callback
        apply_button.callback = self.apply_button_callback
        cancel_button.callback = self.cancel_button_callback

        self.add_item(prev_button)
        self.add_item(page_label)
        self.add_item(next_button)
        self.add_item(add_mod_button)
        self.add_item(apply_button)
        self.add_item(cancel_button)

    async def mod_button_callback(self, interaction: discord.Interaction):
        mod_name = interaction.data['custom_id'].split('_', 1)[1]
        
        if self.staged_mods[mod_name]['status'] == 'enabled':
            self.staged_mods[mod_name]['status'] = 'disabled'
        else:
            self.staged_mods[mod_name]['status'] = 'enabled'
            
        self.update_view()
        await interaction.response.edit_message(view=self)

    async def nav_button_callback(self, interaction: discord.Interaction):
        if interaction.data['custom_id'] == 'nav_next':
            self.page += 1
        elif interaction.data['custom_id'] == 'nav_prev':
            self.page -= 1
        
        self.update_view()
        await interaction.response.edit_message(view=self)

    async def add_mod_button_callback(self, interaction: discord.Interaction):
        instructions = (
            "To add a new mod, use one of the following commands in the chat:\n"
            "• **If you have Nitro:** `!addmod` (attach the file directly)\n"
            "• **If you don't have Nitro:** `!addmod_url <link>` (upload to catbox.moe first)"
        )
        await interaction.response.send_message(instructions, ephemeral=True)


    async def apply_button_callback(self, interaction: discord.Interaction):
        changes_made = False
        for mod_name, new_data in self.staged_mods.items():
            initial_status = self.initial_mods[mod_name]['status']
            if new_data['status'] != initial_status:
                changes_made = True
                if new_data['status'] == 'enabled':
                    old_path = os.path.join(MODS_FOLDER, f"{mod_name}.zip.disabled")
                    new_path = os.path.join(MODS_FOLDER, f"{mod_name}.zip")
                    os.rename(old_path, new_path)
                else:
                    old_path = os.path.join(MODS_FOLDER, f"{mod_name}.zip")
                    new_path = os.path.join(MODS_FOLDER, f"{mod_name}.zip.disabled")
                    os.rename(old_path, new_path)
        
        if changes_made:
            view = RestartView(author=self.author)
            await interaction.response.edit_message(content="✅ Mod changes applied. A server restart is required.", view=view)
            view.message = await interaction.original_response()
        else:
            await interaction.response.edit_message(content="No changes were made.", view=None)
        
        self.stop()

    async def cancel_button_callback(self, interaction: discord.Interaction):
        await interaction.response.edit_message(content="Mod management canceled. No changes were made.", view=None)
        self.stop()

    async def on_timeout(self):
        try:
            await self.message.edit(content="Mod management session timed out. No changes were made.", view=None)
        except discord.NotFound:
            pass

class SuggestCommandView(discord.ui.View):
    def __init__(self, author, original_message, suggested_command):
        super().__init__(timeout=30)
        self.author = author
        self.original_message = original_message
        self.suggested_command = suggested_command
        self.message = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author.id:
            await interaction.response.send_message("You are not authorized to use this button.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Yes", style=discord.ButtonStyle.success)
    async def yes_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        await self.message.delete()
        
        new_message = self.original_message
        parts = new_message.content.split(' ', 1)
        new_content = self.suggested_command
        if len(parts) > 1:
            new_content += " " + parts[1]
        new_message.content = new_content
        
        await on_message(new_message)

    @discord.ui.button(label="No", style=discord.ButtonStyle.grey)
    async def no_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        await self.message.edit(content="Ok, command canceled.", view=None)
        self.stop()

    async def on_timeout(self):
        try:
            if self.message:
                await self.message.edit(content="Command suggestion expired.", view=None)
        except discord.NotFound:
            pass

class MapMenuView(discord.ui.View):
    def __init__(self, author, all_maps):
        super().__init__(timeout=300)
        self.author = author
        self.all_maps = sorted(all_maps)
        self.page = 0
        self.items_per_page = 20
        self.total_pages = math.ceil(len(self.all_maps) / self.items_per_page)
        self.update_view()

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author.id:
            await interaction.response.send_message("You are not authorized to use this button.", ephemeral=True)
            return False
        return True

    def update_view(self):
        self.clear_items()
        
        start_index = self.page * self.items_per_page
        end_index = start_index + self.items_per_page
        maps_on_page = self.all_maps[start_index:end_index]

        for map_name in maps_on_page:
            button = discord.ui.Button(label=map_name, style=discord.ButtonStyle.secondary, custom_id=f"selectmap_{map_name}")
            button.callback = self.map_button_callback
            self.add_item(button)

        prev_button = discord.ui.Button(label="◀️ Prev", style=discord.ButtonStyle.blurple, custom_id="nav_prev", disabled=(self.page == 0))
        page_label = discord.ui.Button(label=f"Page {self.page + 1}/{self.total_pages}", style=discord.ButtonStyle.grey, disabled=True)
        next_button = discord.ui.Button(label="Next ▶️", style=discord.ButtonStyle.blurple, custom_id="nav_next", disabled=(self.page + 1 >= self.total_pages))
        
        prev_button.callback = self.nav_button_callback
        next_button.callback = self.nav_button_callback

        self.add_item(prev_button)
        self.add_item(page_label)
        self.add_item(next_button)

    async def map_button_callback(self, interaction: discord.Interaction):
        map_name = interaction.data['custom_id'].split('_', 1)[1]
        await interaction.response.defer()
        view = MapChangeView(author=self.author, requested_map=map_name)
        prompt_message = await interaction.followup.send(f"⚠️ **Warning:** Changing the map to `{map_name}` will restart the server and kick all connected players. Are you sure?", view=view)
        view.message = prompt_message
        await interaction.message.delete()
        self.stop()

    async def nav_button_callback(self, interaction: discord.Interaction):
        if interaction.data['custom_id'] == 'nav_next':
            self.page += 1
        elif interaction.data['custom_id'] == 'nav_prev':
            self.page -= 1
        
        self.update_view()
        await interaction.response.edit_message(view=self)

    async def on_timeout(self):
        await self.message.edit(content="Map selection menu has expired.", view=None)

@client.event
async def on_ready():
    logging.info(f'--- BeamMP Bot Ready ---')
    logging.info(f'Script Version: {SCRIPT_VERSION}')
    if os.path.exists(TEMP_THUMBNAIL_FOLDER):
        shutil.rmtree(TEMP_THUMBNAIL_FOLDER)
    os.makedirs(TEMP_THUMBNAIL_FOLDER)
    logging.info('------------------------')

@client.event
async def on_message(message):
    if message.author == client.user:
        return

    try:
        # --- Command Guessing Logic ---
        if message.content.startswith('!'):
            parts = message.content.split(' ', 1)
            command = parts[0].lower()
            valid_commands = ['!help', '!status', '!start', '!stop', '!restart', '!map', '!mods', '!modinfo', '!addmod', '!addmod_url', '!mods_map', '!mods_other', '!mods_all', '!mods_vehicle', '!mods_automation']
            
            if command not in valid_commands:
                matches = difflib.get_close_matches(command, valid_commands, n=1, cutoff=0.7)
                if matches:
                    suggested_command = matches[0]
                    view = SuggestCommandView(author=message.author, original_message=message, suggested_command=suggested_command)
                    prompt_message = await message.channel.send(f"Command not found. Did you mean `{suggested_command}`?", view=view)
                    view.message = prompt_message
                return # Stop processing if command is invalid

        # --- !help command ---
        if message.content.lower() == '!help':
            port = "Unknown"
            try:
                config_path = os.path.join(BEAMMP_SERVER_DIR, SERVER_CONFIG_FILE)
                with open(config_path, 'r') as f: config_data = toml.load(f)
                port = config_data.get('General', {}).get('Port', '30814')
            except Exception as e: logging.error(f"Could not read port from config for help command: {e}")

            embed = discord.Embed(title="BeamMP Bot Help", description="Here are the available commands:", color=discord.Color.blue())
            embed.add_field(name="🌐 Server Address", value=f"`{SERVER_ADDRESS}:{port}`", inline=False)
            embed.add_field(name="🚦 Server Management", value="`!status` - Check if the server is online.\n`!start` - Start the server.\n`!stop` - Stop the server.\n`!restart` - Restart the server.", inline=False)
            embed.add_field(name="🗺️ Map Management", value="`!map <map_name>` - Change the server map.\n`!map` - Open an interactive map menu.", inline=False)
            embed.add_field(name="📦 Mod Management", value="`!mods` - Manage all non-map mods.\n`!mods_vehicle` - Manage only vehicles.\n`!mods_automation` - Manage only Automation cars.\n`!mods_map` - Manage map mods.\n`!mods_other` - Manage other mods.\n`!mods_all` - Manage all mods.\n`!modinfo <mod_name>` - Get details for a mod.", inline=False)
            embed.add_field(name="📎 Add Mod (Nitro Required)", value="`!addmod`\nAttach the `.zip` file directly to your message.", inline=False)
            embed.add_field(name="🔗 Add Mod (No Nitro)", value="1. Go to **catbox.moe** (200MB limit) and upload your `.zip` file.\n2. Copy the link it gives you.\n3. Use the command: `!addmod_url <link>`", inline=False)
            
            available_maps = ALLOWED_MAPS.copy()
            os.makedirs(MODS_FOLDER, exist_ok=True)
            for filename in os.listdir(MODS_FOLDER):
                filepath = os.path.join(MODS_FOLDER, filename)
                if os.path.isfile(filepath) and (filename.lower().endswith('.zip') or filename.lower().endswith('.zip.disabled')):
                    mod_details = get_mod_details(filepath)
                    if mod_details and mod_details['type'] == 'map':
                        if mod_details['name'] and mod_details['name'] not in available_maps:
                            available_maps.append(mod_details['name'])
            
            map_list_text = "\n".join(sorted(available_maps, key=str.lower))
            embed.add_field(name="✅ Available Maps", value=f"```\n{map_list_text}\n```", inline=False)
            embed.set_footer(text="Note: Only vehicle mods should be added. To add a new map, please DM @meddler2.0")
            await message.channel.send(embed=embed)
            return

        # --- Server Management Commands ---
        if message.content.lower() == '!status':
            try:
                online = is_server_running()
                status_text = "Online" if online else "Offline"
                status_color = discord.Color.green() if online else discord.Color.red()
                status_icon = "🟢" if online else "🔴"
                
                os.makedirs(MODS_FOLDER, exist_ok=True)
                num_mods = len([name for name in os.listdir(MODS_FOLDER) if name.endswith('.zip')])
                
                active_map = "Unknown"
                port = "Unknown"
                thumbnail_file = None
                
                config_path = os.path.join(BEAMMP_SERVER_DIR, SERVER_CONFIG_FILE)
                with open(config_path, 'r') as f: config_data = toml.load(f)
                map_path = config_data.get('General', {}).get('Map', '/levels/Unknown/info.json')
                active_map = map_path.split('/')[2]
                port = config_data.get('General', {}).get('Port', '30814')

                embed = discord.Embed(title="Server Status", color=status_color)
                
                if active_map in ALLOWED_MAPS:
                    map_data_folder = os.path.join(BASEGAME_LEVEL_DATA_FOLDER, active_map)
                    if os.path.isdir(map_data_folder):
                        for f in os.listdir(map_data_folder):
                            if f.lower().endswith(('.jpg', '.jpeg', '.png')):
                                preview_path = os.path.join(map_data_folder, f)
                                thumbnail_file = discord.File(preview_path, filename=f)
                                embed.set_image(url=f"attachment://{f}")
                                break
                else:
                    for filename in os.listdir(MODS_FOLDER):
                        filepath = os.path.join(MODS_FOLDER, filename)
                        mod_details = get_mod_details(filepath)
                        if mod_details and mod_details['name'] == active_map:
                            thumbnail_path = get_mod_thumbnail(filepath, active_map)
                            if thumbnail_path:
                                thumbnail_file = discord.File(thumbnail_path, filename=os.path.basename(thumbnail_path))
                                embed.set_image(url=f"attachment://{os.path.basename(thumbnail_path)}")
                            break
                
                embed.add_field(name="Status", value=f"{status_icon} {status_text}", inline=False)
                embed.add_field(name="Server Address", value=f"`{SERVER_ADDRESS}:{port}`", inline=False)
                embed.add_field(name="Active Map", value=f"`{active_map}`", inline=True)
                embed.add_field(name="Mods Enabled", value=f"`{num_mods}`", inline=True)
                await message.channel.send(embed=embed, file=thumbnail_file)

            except FileNotFoundError:
                await message.channel.send(f"❌ **Error:** Could not find the server config file at `{SERVER_CONFIG_FILE}`. Please check the `BEAMMP_SERVER_DIR` path in the script.")
            except Exception as e:
                await message.channel.send(f"❌ An unexpected error occurred while checking the status. Please check the console.")
                logging.error(f"ERROR in !status command: {e}")
            return

        if message.content.lower() == '!start':
            if is_server_running(): await message.channel.send("⚠️ Server is already running."); return
            await message.channel.send("🟢 Server is starting... Please wait a few seconds.")
            start_server()
            await asyncio.sleep(4)
            if is_server_running(): await message.channel.send("✅ Server should now be **Online**.")
            else: await message.channel.send("❌ Server failed to start. Please check the server console for errors.")
            return

        if message.content.lower() == '!stop':
            if not is_server_running(): await message.channel.send("⚠️ Server is already offline."); return
            await message.channel.send("🔴 Server is stopping... Please wait a few seconds.")
            stop_server()
            await asyncio.sleep(3)
            if not is_server_running(): await message.channel.send("✅ Server is now **Offline**.")
            else: await message.channel.send("❌ Server failed to stop. It might need to be stopped manually.")
            return

        if message.content.lower() == '!restart':
            await message.channel.send("🔄 Restarting server... Please wait about 8 seconds.")
            if is_server_running():
                stop_server()
                await asyncio.sleep(3)
            start_server()
            await asyncio.sleep(4)
            if is_server_running(): await message.channel.send("✅ Server has been restarted and should be **Online**.")
            else: await message.channel.send("❌ Server failed to restart. Please check the console.")
            return

        # --- Mod Management Command ---
        if message.content.lower().startswith('!modinfo'):
            parts = message.content.split(' ', 1)
            if len(parts) < 2:
                await message.channel.send("Usage: `!modinfo <mod_name>`"); return
            
            mod_name_query = parts[1].strip()
            all_mods = get_mods_list()
            all_mod_names = list(all_mods.keys())
            
            found_mod = None
            for mod_name in all_mod_names:
                if mod_name.lower() == mod_name_query.lower():
                    found_mod = mod_name
                    break
            
            if found_mod:
                await show_mod_info(message.channel, found_mod)
            else:
                normalized_query = mod_name_query.lower().replace('_', '').replace(' ', '')
                keyword_matches = []
                for mod_name in all_mod_names:
                    normalized_mod_name = mod_name.lower().replace('_', '').replace(' ', '')
                    if normalized_query in normalized_mod_name:
                        keyword_matches.append(mod_name)
                
                if len(keyword_matches) == 1:
                    suggested_mod = keyword_matches[0]
                    view = SuggestModInfoView(author=message.author, suggested_mod=suggested_mod)
                    prompt_message = await message.channel.send(f"Mod not found. Did you mean `{suggested_mod}`?", view=view)
                    view.message = prompt_message
                elif len(keyword_matches) > 1:
                    await message.channel.send(f"Found multiple possible mods: `{'`, `'.join(keyword_matches)}`\nPlease be more specific.")
                else:
                    matches = difflib.get_close_matches(mod_name_query, all_mod_names, n=1)
                    if matches:
                        suggested_mod = matches[0]
                        view = SuggestModInfoView(author=message.author, suggested_mod=suggested_mod)
                        prompt_message = await message.channel.send(f"Mod not found. Did you mean `{suggested_mod}`?", view=view)
                        view.message = prompt_message
                    else:
                        await message.channel.send(f"❌ Could not find a mod matching `{mod_name_query}`.")
            return


        if message.content.lower().startswith('!mods'):
            all_mod_details = get_all_mod_details_with_status()
            
            command = message.content.lower().split(' ')[0]
            
            title = "Mod Manager"
            types_to_show = []

            if command == '!mods':
                title = "Vehicle & Other Mod Manager"
                types_to_show = ['vehicle', 'automation', 'other']
            elif command == '!mods_vehicle':
                title = "Vehicle Mod Manager"
                types_to_show = ['vehicle']
            elif command == '!mods_automation':
                title = "Automation Mod Manager"
                types_to_show = ['automation']
            elif command == '!mods_map':
                title = "Map Mod Manager"
                types_to_show = ['map']
            elif command == '!mods_other':
                title = "Other Mods Manager"
                types_to_show = ['other']
            elif command == '!mods_all':
                title = "All Mods Manager"
                types_to_show = ['vehicle', 'automation', 'map', 'other', 'error']
            
            filtered_mods = {name: data for name, data in all_mod_details.items() if data['type'] in types_to_show}

            if not filtered_mods:
                await message.channel.send("No mods of that type were found.")
                return

            view = ModListView(author=message.author, initial_mods=filtered_mods, title=title)
            view.message = await message.channel.send(f"**{title}**\nManage server mods by toggling their status below:", view=view)
            return

        # --- Mod Upload Commands ---
        if message.content.lower().startswith('!addmod') or message.content.lower().startswith('!addmod_url'):
            temp_path = ""
            original_filename = ""
            try:
                if message.content.lower().startswith('!addmod_url'):
                    parts = message.content.split(' ', 1)
                    if len(parts) < 2: await message.channel.send("❌ Please provide a URL."); return
                    url = parts[1].strip('<>')
                    domain = url.split('/')[2]
                    if not any(allowed in domain for allowed in ALLOWED_DOMAINS): await message.channel.send(f"❌ Untrusted domain: `{domain}`."); return
                    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'}
                    with requests.get(url, stream=True, timeout=15, headers=headers) as r:
                        r.raise_for_status()
                        original_filename = sanitize_filename(r.headers.get('content-disposition', ''), url)
                        if not original_filename: await message.channel.send("❌ Could not determine filename from link."); return
                        temp_path = os.path.join(".", f"temp_{original_filename}")
                        await message.channel.send(f"Downloading `{original_filename}`...")
                        with open(temp_path, 'wb') as f:
                            for chunk in r.iter_content(chunk_size=8192): f.write(chunk)
                else:
                    if not message.attachments: await message.channel.send("❌ You need to attach a mod file (`.zip`)."); return
                    attachment = message.attachments[0]
                    if not attachment.filename.lower().endswith('.zip'): await message.channel.send(f"❌ Invalid file type: `{attachment.filename}`."); return
                    original_filename = attachment.filename
                    temp_path = os.path.join(".", f"temp_{original_filename}")
                    await message.channel.send(f"Downloading `{original_filename}`...")
                    await attachment.save(temp_path)
                
                await message.channel.send(f"Inspecting `{original_filename}`...")
                
                mod_details = get_mod_details(temp_path)

                if not mod_details or not mod_details['name']:
                    os.remove(temp_path)
                    await message.channel.send(f"❌ **Error:** Could not identify `{original_filename}` as a valid mod. Please ensure it has a correctly formatted `info.json` file."); return

                internal_mod_name = mod_details['name']
                standardized_filename = f"{internal_mod_name}.zip"
                destination_path = os.path.join(MODS_FOLDER, standardized_filename)

                if os.path.exists(destination_path):
                    view = ReplaceModView(author=message.author, temp_path=temp_path, dest_path=destination_path, filename=standardized_filename)
                    prompt_message = await message.channel.send(f"⚠️ A mod named `{standardized_filename}` already exists. Do you want to replace it?", view=view)
                    view.message = prompt_message
                else:
                    shutil.move(temp_path, destination_path)
                    view = RestartView(author=message.author)
                    prompt_message = await message.channel.send(f"✅ Successfully added mod: `{standardized_filename}`.\n\nA server restart is required. Would you like to restart now?", view=view)
                    view.message = prompt_message

            except Exception as e:
                if temp_path and os.path.exists(temp_path): os.remove(temp_path)
                print(f"ERROR: An error occurred during mod upload. {e}")
                await message.channel.send("❌ An unexpected error occurred during the upload.")
            return

        # --- !map command ---
        if message.content.startswith('!map'):
            parts = message.content.split(' ', 1)
            
            available_maps = ALLOWED_MAPS.copy()
            os.makedirs(MODS_FOLDER, exist_ok=True)
            for filename in os.listdir(MODS_FOLDER):
                filepath = os.path.join(MODS_FOLDER, filename)
                if os.path.isfile(filepath) and (filename.lower().endswith('.zip') or filename.lower().endswith('.zip.disabled')):
                    mod_details = get_mod_details(filepath)
                    if mod_details and mod_details['type'] == 'map':
                        if mod_details['name'] and mod_details['name'] not in available_maps:
                            available_maps.append(mod_details['name'])

            if len(parts) == 1: # User just typed "!map"
                view = MapMenuView(author=message.author, all_maps=available_maps)
                await message.channel.send("Please select a map to switch to:", view=view)
                return

            requested_map = parts[1].strip().lower()

            if requested_map in available_maps:
                view = MapChangeView(author=message.author, requested_map=requested_map)
                prompt_message = await message.channel.send("⚠️ **Warning:** Changing the map will restart the server and kick all connected players. Are you sure?", view=view)
                view.message = prompt_message
            else:
                normalized_request = requested_map.replace('_', '').replace(' ', '')
                keyword_matches = []
                for map_name in available_maps:
                    normalized_map_name = map_name.replace('_', '').replace(' ', '')
                    if normalized_request in normalized_map_name:
                        keyword_matches.append(map_name)

                if len(keyword_matches) == 1:
                    suggested_map = keyword_matches[0]
                    view = SuggestMapView(author=message.author, suggested_map=suggested_map)
                    prompt_message = await message.channel.send(f"Map not found. Did you mean `{suggested_map}`?", view=view)
                    view.message = prompt_message
                elif len(keyword_matches) > 1:
                    await message.channel.send(f"Found multiple possible mods: `{'`, `'.join(keyword_matches)}`\nPlease be more specific.")
                else:
                    matches = difflib.get_close_matches(requested_map, list(available_maps), n=1)
                    if matches:
                        suggested_map = matches[0]
                        view = SuggestMapView(author=message.author, suggested_map=suggested_map)
                        prompt_message = await message.channel.send(f"Map not found. Did you mean `{suggested_map}`?", view=view)
                        view.message = prompt_message
                    else:
                        await message.channel.send(f"Sorry, '{requested_map}' is not an allowed map.")
            return

    except Exception as e:
        logging.error(f"--- UNCAUGHT ERROR IN on_message ---")
        logging.error(f"Message: '{message.content}' from {message.author}")
        logging.error(traceback.format_exc())
        await message.channel.send("❌ A critical error occurred. Please check the bot's log file for details.")

if __name__ == "__main__":
    if not TOKEN or TOKEN == "PASTE_YOUR_DISCORD_BOT_TOKEN_HERE":
        logging.critical("CRITICAL: Discord Token has not been set in config.toml or .env file!")
    else:
        client.run(TOKEN)

# Script version: 2025-07-31 16:27:00
