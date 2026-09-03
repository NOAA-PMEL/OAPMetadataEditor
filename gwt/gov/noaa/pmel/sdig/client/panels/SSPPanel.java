package gov.noaa.pmel.sdig.client.panels;

import gov.noaa.pmel.sdig.client.Constants;

/**
 * Created by lk
 */
public class SSPPanel extends RequiredVariablePanel {
    public SSPPanel() {
        super(Constants.SECTION_SSP);
        showTable = false;
        heading.setText("Enter Sea Surface Pressure Measurement Information");
    }

}
