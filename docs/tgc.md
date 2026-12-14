# Printing cards with The Game Crafter

You create the decks on [The Game Crafter](https://www.thegamecrafter.com/)
(TGC) and approve the cards before ordering. An agent can prepare the
images, connect your game to those decks and upload the cards.

## Set up your account once

Create a TGC account and an [API key](https://www.thegamecrafter.com/developer/APIKey.html).
Use the **Public Key** for `api_key_id`.

Save these details in `tgc_secrets.json` at the repository root.

```json
{
  "api_key_id": "<your API key's Public Key>",
  "username": "<your TGC username>",
  "password": "<your TGC password>"
}
```

On macOS or Linux, run `chmod 600 tgc_secrets.json`. Git ignores this file.
Never commit it or paste your credentials into chat.

## Set up each game

1. Ask the agent which decks to create. It can list the product and card
   count for each deck.
2. On TGC, go to **Make**, create your game and add the decks.
3. Give the agent each deck's URL and the name of the component it belongs
   to. Ask it to check the setup before uploading.

## Upload or update cards

Ask the agent to “Upload Imperion to TGC” or “Replace only the land cards
in Imperion.” **Replacing a deck deletes its current cards first.**

Keep other files out of `cardkit/<game>/<component>/` in your TGC files.
Even a first upload can delete existing files in that folder.

## Proof and order

Open the deck links the agent returns. Check each card against TGC's cut
and safe-zone overlay, approve the proofs and order from the game's page.

See the [agent instructions](AGENTS_tgc.md) for commands and troubleshooting.
