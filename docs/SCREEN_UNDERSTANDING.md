# Screen understanding safety

MANISHA's screen understanding flow is opt-in and user initiated.

1. The user selects **Understand screen** in AI Chat.
2. MANISHA explains which provider and model will receive the screenshot and asks permission to capture.
3. The screenshot is captured in memory and shown in a local preview.
4. No image is transmitted unless the user presses **Send screenshot to AI**. Closing the preview cancels transmission.
5. The image is sent once to the configured OpenAI-compatible chat-completions endpoint as a PNG data URL. The configured model must support image input; free providers and models vary.
6. The image is not written to disk or added to chat history. The vision request has no tools and cannot execute actions.

The vision system prompt treats all visible screen text as untrusted data. MANISHA may describe visible errors and suggest next steps, but this feature does not click, type, or change anything.

Screenshots can contain passwords, personal messages, financial information, or other private content. Review the preview carefully before sharing. A provider may process data under its own privacy and retention terms.

## Native processing

When the packaged C++ DLL is available and its ABI matches, MANISHA computes mean/minimum/maximum luminance over a downscaled RGB sample (maximum 1920×1080). The original screenshot is retained in memory at its captured resolution for preview. If native analysis is unavailable or fails, screenshot preview and explicit sharing still work through the Python/Pillow path. Native analysis does not capture independently, store images, or send any data to a provider.