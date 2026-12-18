/**
 * The two statements of Guardian's panel, as boxes that the user ticks. Nothing is ticked
 * beforehand. Under a result that reads "clear" the panel names what the request of that result
 * declared.
 */
import React from 'react';
import { Box, Checkbox, FormControlLabel, Typography } from '@mui/material';
import { STATEMENTS, declaredInTheRequest } from './declaration';

const TheStatementsOfTheUser = ({ asks, declared, onDeclare, sent, clear }) => {
  const inTheRequest = declaredInTheRequest(sent);
  return (
    <Box data-testid="declaration" sx={{ mb: 2 }}>
      <Typography variant="body2">
        Guardian cannot see this in the values. Tick only what is true of these data.
      </Typography>
      {asks.map((name) => (
        <Box key={name}>
          <FormControlLabel
            control={(
              <Checkbox
                size="small"
                checked={Boolean(declared[name])}
                onChange={(event) => onDeclare(name, event.target.checked)}
              />
            )}
            label={STATEMENTS[name]}
          />
        </Box>
      ))}
      {clear && inTheRequest.length > 0 && (
        <Typography variant="body2" data-testid="declared-by-you">
          Declared by you: {inTheRequest.join('; ')}.
        </Typography>
      )}
    </Box>
  );
};

export default TheStatementsOfTheUser;
