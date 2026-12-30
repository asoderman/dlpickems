import './TwitchEmbed.css'

/** The live stream. Twitch only plays on the site named as its `parent`. */
export function TwitchEmbed({ channel }: { channel: string }) {
  const params = new URLSearchParams({
    channel,
    parent: window.location.hostname,
    muted: 'true',
    autoplay: 'false',
  })
  return (
    <section className="twitch">
      <h2>Watch Deadlock Night Shift</h2>
      <iframe
        src={`https://player.twitch.tv/?${params}`}
        title={`${channel} on Twitch`}
        allowFullScreen
      />
      <a href={`https://www.twitch.tv/${channel}`} target="_blank" rel="noreferrer">
        Open on Twitch
      </a>
    </section>
  )
}
