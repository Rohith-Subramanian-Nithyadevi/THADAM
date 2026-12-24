// Shared test setup (Stage 8). Screens are now loaded on first use (React.lazy). Under a full parallel run the first
// import of a large screen could take longer than a test's wait, which made a few tests fail at random. Every screen
// module is loaded here, before the tests of a file start, so lazy() resolves from the module cache at once; findBy and
// waitFor also wait up to 5 s instead of 1 s. A passing test still finishes as soon as the screen appears.
import { configure } from '@testing-library/react'

import.meta.glob('../pages/*.tsx', { eager: true })
// jsdom has <dialog> but not showModal/close. The browser's own behaviour is checked in Chromium (docs/frontend/tools).
HTMLDialogElement.prototype.showModal ??= function show(this: HTMLDialogElement) { this.setAttribute('open', '') }
HTMLDialogElement.prototype.close ??= function shut(this: HTMLDialogElement) { this.removeAttribute('open') }
configure({ asyncUtilTimeout: 5000 })
