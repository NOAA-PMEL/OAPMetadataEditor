package gov.noaa.pmel.sdig.client.panels;

import gov.noaa.pmel.sdig.client.Constants;
import gov.noaa.pmel.sdig.shared.bean.Variable;

import java.util.Collections;

/**
 * Created by rhs on 2/27/17.
 */
public class SalinityPanel extends RequiredVariablePanel {
    public SalinityPanel() {
        super(Constants.SECTION_SALINITY);
        showTable = false;
        heading.setText("Enter Salinity Measurement Information");
//        fullVariableName.setText("Salinity");
//        fullVariableName.setEnabled(false);
//        fullVariableName.setAllowBlank(false);
    }
}
