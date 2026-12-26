/**
 * What an admin typed as a Steam account: an id3, or a profile URL to resolve. A bare
 * SteamID64 is sent as a URL, since it needs converting too.
 */
export function steamAccountFields(
  entry: string,
): { account_id: number } | { steam_profile_url: string } {
  const value = entry.trim()
  if (/^7656119\d{10}$/.test(value)) {
    return { steam_profile_url: `https://steamcommunity.com/profiles/${value}` }
  }
  return /^\d+$/.test(value)
    ? { account_id: Number(value) }
    : { steam_profile_url: value }
}
