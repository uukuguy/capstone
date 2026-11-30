import {lazy, Suspense, type ComponentProps} from 'react'

const ThreadFixtureApp = lazy(() => import('./ThreadFixtureApp'))

export default function LazyThreadFixtureApp(props: ComponentProps<typeof ThreadFixtureApp>) {
  return <Suspense fallback={<main role="status">正在加载对话…</main>}>
    <ThreadFixtureApp {...props} />
  </Suspense>
}
