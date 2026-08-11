"""DMC theme tokens for the SDIS Metaeditor.

The look is ported from the React frontend (src/index.css): a dark navy header,
a navy section-tab bar, and a calm blue/white/slate body. The header uses the
user's #06162B. Layout chrome lives in assets/styles.css; this only configures
the Mantine component defaults.
"""

# Mantine theme object passed to dmc.MantineProvider.
MANTINE_THEME = {
    "primaryColor": "blue",
    "fontFamily": "'Inter', 'Segoe UI', system-ui, sans-serif",
    "defaultRadius": "sm",
    "components": {
        "TextInput": {"defaultProps": {"size": "sm"}},
        "Textarea": {"defaultProps": {"size": "sm"}},
        "Select": {"defaultProps": {"size": "sm"}},
        "Autocomplete": {"defaultProps": {"size": "sm"}},
        "Button": {"defaultProps": {"radius": "sm"}},
    },
}
