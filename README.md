# Pie Assistant Custom Integration

Welcome to the **Pie Assistant Integration** repository! This custom component bridges your local **Home Assistant OS** core with the external Pie Assistant AI containers[cite: 1]. It intercepts your voice commands, processes the natural language using a custom-built, rule-based NLU algorithm, and routes the data to either your smart home devices or the local AI RAG pipeline.
---

## ✨ Integration Features

This integration runs directly inside the Home Assistant core and acts as the intelligent traffic director for your voice commands:

* **Custom Conversational Agent:** Bypasses standard limitations by providing a dedicated conversational intent pipeline.
* **Rule-Based NLU Matching:** Maps natural language commands to your specific home setup. It extracts operational intents, domains, and areas, then ranks possible entity matches using exact aliases, display names, and device IDs[cite: 1].
* **Seamless Action Execution:** Formulates JSON payloads to instantly execute smart home commands (like turning on lights or setting the AC) locally without AI latency.
* **AI Fallback Routing:** If a command is not a direct device action, the integration automatically forwards the query via an HTTP POST request to your locally hosted RAG engine and Ollama service.
* **Audible Feedback:** Loops a custom "thinking" audio track via your designated media player to provide immediate user feedback while the edge AI generates a response.

---

## 🛠️ Manual Installation (via SMB)

To maintain a secure and fully localized environment, this integration is installed manually using the official **Samba share (SMB)** add-on.

### Step 1: Install the Samba Share Add-on
1. Open your Home Assistant dashboard.
2. Navigate to **Settings** > **Add-ons** > **Add-on Store**.
3. Search for **Samba share** and click **Install**.
4. Once installed, go to the **Configuration** tab. Define a **Username** and **Password** (these are required for the add-on to start), save your changes, and click **Start** on the Info tab.

### Step 2: Access the File System
1. From your personal computer, connect to your Home Assistant network drive:
   * **Windows:** Open File Explorer and type `\\<your-home-assistant-IP>\config`
   * **Mac:** Open Finder, press `Cmd + K`, and type `smb://<your-home-assistant-IP>/config`.
2. Enter the Username and Password you created in the Samba add-on configuration.

### Step 3: Transfer the Integration
1. Inside the `config` directory, look for a folder named `custom_components`. If it does not exist, create a new folder and name it exactly `custom_components`.
2. Drag and drop the `pie_assistant` folder from this repository directly into the `custom_components` directory.
3. Restart your Home Assistant system to ensure the OS recognizes the new integration code.

---

## ⚙️ Setup & Configuration

Once Home Assistant has restarted, you need to configure the integration through the UI:

1. Navigate to **Settings** > **Devices & Services**.
2. Click the **Add Integration** button in the bottom right corner and search for **Pie Assistant**.
3. Fill in the required configuration fields:
   * **Backend URL:** Enter the internal network address of your Pie Assistant AI add-on container.
   * **Media Player:** Select the target media player for text-to-speech output.
   * **Thinking Sound:** Provide the path to the MP3 file that will play while the AI processes complex requests.
4. Submit the configuration. Your Pie Assistant is now fully integrated and ready to receive voice commands!
