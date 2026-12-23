import re
import sys
from pathlib import Path


source = Path(sys.argv[1]).read_text()
for name in ('extractPromptText', 'hasAnthropicSpecificFields', 'extractOpenAIText',
             'extractAnthropicText', 'extractAnthropicContentBlock',
             'extractAnthropicDocument', 'extractAnthropicSearchResult', 'extractTopLevelSystem'):
    source = re.sub(r'\b' + name + r'\b', 'baseline' + name[0].upper() + name[1:], source)
source = re.sub(r'type extractResult struct \{.*?\n\}\n', '', source, flags=re.S)
Path(sys.argv[2]).write_text(source)
