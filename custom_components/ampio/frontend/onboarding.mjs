/** Select an explicit connection without falling back to an unrelated gateway. */
export function selectPanelEntry(entries, search = "") {
  const params = new URLSearchParams(search);
  if (params.has("entry_id"))
    return (
      entries.find((entry) => entry.entry_id === params.get("entry_id")) || null
    );
  if (params.has("setup"))
    return (
      entries.find((entry) => entry.setup_id === params.get("setup")) || null
    );
  return entries[0] || null;
}
