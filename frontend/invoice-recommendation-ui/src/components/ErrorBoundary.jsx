import React from 'react';

export default class ErrorBoundary extends React.Component {
  state = { hasError: false };
  static getDerivedStateFromError() { return { hasError: true }; }
  render() {
    if (this.state.hasError) {
      return <div className="state-msg err">Something went wrong while rendering this section.</div>;
    }
    return this.props.children;
  }
}
