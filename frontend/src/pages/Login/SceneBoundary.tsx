import { Component, type ReactNode } from 'react'

/** The animation is decoration: if a part of it fails, it disappears and the form keeps working. */
export default class SceneBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  render() {
    return this.state.failed ? null : this.props.children
  }
}
