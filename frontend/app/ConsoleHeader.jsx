import Link from 'next/link';

export default function ConsoleHeader({current, connection}) {
  return <header className="masthead">
    <Link className="wordmark" href="/" aria-label="Sentinel home"><i aria-hidden="true"/>SENTINEL</Link>
    <nav className="console-nav" aria-label="Main navigation">
      <Link href="/" aria-current={current === 'console' ? 'page' : undefined}>{process.env.NEXT_PUBLIC_SENTINEL_MODE === 'replay' ? 'Recorded replay' : 'Live console'}</Link>
      <Link href="/research" aria-current={current === 'research' ? 'page' : undefined}>Research</Link>
    </nav>
    {connection && <span className={'connection ' + (connection === 'API unavailable' ? 'bad' : '')}>{connection}</span>}
  </header>;
}
