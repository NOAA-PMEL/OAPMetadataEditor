package gov.noaa.pmel.sdig.client.panels;

import com.google.gwt.cell.client.FieldUpdater;
import com.google.gwt.core.client.GWT;
import com.google.gwt.dom.client.NativeEvent;
import com.google.gwt.dom.client.Style;
import com.google.gwt.event.dom.client.ChangeEvent;
import com.google.gwt.event.dom.client.ClickEvent;
import com.google.gwt.event.dom.client.ClickHandler;
import com.google.gwt.event.logical.shared.ValueChangeEvent;
import com.google.gwt.event.shared.EventBus;
import com.google.gwt.safehtml.shared.SimpleHtmlSanitizer;
import com.google.gwt.uibinder.client.UiBinder;
import com.google.gwt.uibinder.client.UiField;
import com.google.gwt.uibinder.client.UiHandler;
import com.google.gwt.user.cellview.client.Column;
import com.google.gwt.user.cellview.client.*;
import com.google.gwt.user.client.Window;
import com.google.gwt.user.client.ui.HTMLPanel;
import com.google.gwt.view.client.CellPreviewEvent;
import com.google.gwt.view.client.ListDataProvider;
import com.google.gwt.view.client.RangeChangeEvent;
import gov.noaa.pmel.sdig.client.ClientFactory;
import gov.noaa.pmel.sdig.client.Constants;
import gov.noaa.pmel.sdig.client.OAPMetadataEditor;
import gov.noaa.pmel.sdig.client.TableContextualType;
import gov.noaa.pmel.sdig.client.event.SectionSave;
import gov.noaa.pmel.sdig.client.event.SectionUpdater;
import gov.noaa.pmel.sdig.client.oracles.InstrumentSuggestOracle;
import gov.noaa.pmel.sdig.client.oracles.ObservationTypeSuggestOracle;
import gov.noaa.pmel.sdig.client.oracles.VariableSuggestOracle;
import gov.noaa.pmel.sdig.client.widgets.ButtonDropDown;
import gov.noaa.pmel.sdig.shared.bean.Variable;
import org.gwtbootstrap3.client.ui.*;
import org.gwtbootstrap3.client.ui.constants.ButtonSize;
import org.gwtbootstrap3.client.ui.constants.ButtonType;
import org.gwtbootstrap3.client.ui.constants.IconType;
import org.gwtbootstrap3.client.ui.gwt.ButtonCell;
import org.gwtbootstrap3.client.ui.gwt.CellTable;
import org.gwtbootstrap3.extras.notify.client.constants.NotifyPlacement;
import org.gwtbootstrap3.extras.notify.client.constants.NotifyType;
import org.gwtbootstrap3.extras.notify.client.ui.Notify;
import org.gwtbootstrap3.extras.notify.client.ui.NotifySettings;

import java.util.*;

/**
 * Created by rhs on 3/8/17.
 */
public class RequiredVariablePanel extends FormPanel<Variable> implements GetsDirty<Variable> {

    Variable displayedVariable = null;

    // Maybe someday this will be used dynamically
    // currently prevents requiring observation details (in-situ, etc) and Measured/Calculated
    private static boolean strict = false;

    @UiField
    Heading heading;

    // 001 Variable abbreviation in data files
    @UiField
    TextBox abbreviation;

    // 002 Observation type
    @UiField (provided = true)
    SuggestBox observationType;

    @UiField
    Button showObservationListButton;

//    // 003 Manipulation method
//    @UiField
//    TextArea manipulationMethod;

//    // 004 In-situ observation / manipulation condition / response variable
//    @UiField
//    ButtonDropDown observationDetail;

    // 005 Variable unit
    @UiField
    TextBox units;

    // 006 Measured or calculated
    @UiField
    ButtonDropDown measured;

    // 007 Calculation method and parameters
    @UiField
    TextArea calculationMethod;

    // 008 Sampling instrument
    @UiField (provided = true)
    SuggestBox samplingInstrument;

    // 009 Analyzing instrument
    @UiField (provided = true)
    SuggestBox analyzingInstrument;

    @UiField Button showSamplingInstrumentListButton;
    @UiField Button showAnalyzingInstrumentListButton;

    // 010 Detailed sampling and analyzing information
    @UiField
    TextArea detailedInformation;

    // 011 Field replicate information
    @UiField
    TextArea fieldReplicate;

    // 020 Uncertainty
    @UiField
    TextArea uncertainty;

    // 021 Data quality flag description
    @UiField
    ButtonDropDown qcApplied;

    // 022 Researcher Name
    @UiField
    TextBox researcherName;

    // 023 Researcher Institution
    @UiField
    TextBox researcherInstitution;

    // 035 Full variable name
    @UiField// (provided = true)
    TextBox fullVariableName;

//    @UiField
//    Button showVariableListButton;

    // 045 Method reference (citation)
    @UiField
    TextArea referenceMethod;

// biological fields
//    // 026 Biological subject
//    @UiField
//    TextBox biologicalSubject;
//
//    // 032 Duration (for settlement/colonization methods)
//    @UiField
//    TextBox duration;
//
//    // 040 Life stage of the biological subject
//    @UiField
//    TextBox lifeStage;
//
//    // 051 Species Identification code
//    @UiField
//    TextBox speciesIdCode;


    // The form groups that hold the labels and form entry widgets (textbox, textarea and dropdowns).

    // 001 Variable abbreviation in data files
    @UiField
    FormGroup abbreviationForm;

    // 002 Observation type
    @UiField
    FormGroup observationTypeForm;

//    // 003 Manipulation method
//    @UiField
//    FormGroup manipulationMethodForm;

//    // 004 In-situ observation / manipulation condition / response variable
//    @UiField
//    FormGroup observationDetailForm;

    // 005 Variable unit
    @UiField
    FormGroup unitsForm;

    // 006 Measured or calculated
    @UiField
    FormGroup measuredForm;

    // 007 Calculation method and parameters
    @UiField
    FormGroup calculationMethodForm;

    // 008 Sampling instrument
    @UiField
    FormGroup samplingInstrumentForm;

    // 009 Analyzing instrument
    @UiField
    FormGroup analyzingInstrumentForm;

    // 010 Detailed sampling and analyzing information
    @UiField
    FormGroup detailedInformationForm;

    // 011 Field replicate information
    @UiField
    FormGroup fieldReplicateForm;

    // 020 Uncertainty
    @UiField
    FormGroup uncertaintyForm;

    // 021 Data quality flag description
    @UiField
    FormGroup qcAppliedForm;

    // 022 Researcher Name
    @UiField
    FormGroup researcherNameForm;

    // 023 Researcher Institution
    @UiField
    FormGroup researcherInstitutionForm;

    // 035 Full variable name
    @UiField
    FormGroup fullVariableNameForm;

    // 045 Method reference (citation)
    @UiField
    FormGroup referenceMethodForm;

// biological fields
//    // 026 Biological subject
//    @UiField
//    FormGroup biologicalSubjectForm;
//
//    // 032 Duration (for settlement/colonization methods)
//    @UiField
//    FormGroup durationForm;
//
//    // 040 Life stage of the biological subject
//    @UiField
//    FormGroup lifeStageForm;
//
//    // 051 Species Identification code
//    @UiField
//    FormGroup speciesIdCodeForm;

    // new var for 14.3.1
    // Quality control
    @UiField
    TextArea qcSchemeName;
    @UiField
    FormGroup qcSchemeNameForm;

    // Abbreviation of data quality flag scheme
    @UiField
    TextBox qcVariableName;
    @UiField
    FormGroup qcVariableNameForm;

    // Changes to Method or SOP
    @UiField
    TextArea sopChanges;
    @UiField
    FormGroup sopChangesForm;

    // Collection method (e.g. bottle sampling)
    @UiField
    TextBox collectionMethod;
    @UiField
    FormGroup collectionMethodForm;

    // Analyzing information with citation
    @UiField
    TextArea analyzingInformation;

    @UiField
    FormGroup analyzingInformationForm;

    ListDataProvider<Variable> variableData = new ListDataProvider<Variable>();
    private SimplePager cellTablePager = new SimplePager();

//    @UiField
//    Button save;

    ClientFactory clientFactory = GWT.create(ClientFactory.class);
    EventBus eventBus = clientFactory.getEventBus();

    boolean showTable = true;
    boolean editing = false;

    Variable editVariable;
    int editIndex = -1;
    int pageSize = 3;

    ButtonCell editButton = new ButtonCell(IconType.EDIT, ButtonType.PRIMARY, ButtonSize.EXTRA_SMALL);
    ButtonCell deleteButton = new ButtonCell(IconType.TRASH, ButtonType.DANGER, ButtonSize.EXTRA_SMALL);

    VariableSuggestOracle variableSuggestOracle = new VariableSuggestOracle();
    InstrumentSuggestOracle instrumentSuggestOracle = new InstrumentSuggestOracle();
    ObservationTypeSuggestOracle observationTypeSuggestOracle = new ObservationTypeSuggestOracle();
    private String MODE_EDIT = "Edit";
    private String MODE_CANCEL = "Cancel";

    int INACTIVE = -1;
    int activeRow = INACTIVE;
    private boolean isActiveRow(int index) {
        return ( index == activeRow );
    }

    public void reset() {
        form.reset();
        displayedVariable = null;
        editIndex = -1;
        editing = false;
        if ( editVariable != null ) {
            show(editVariable);
            editVariable = null;
        }
        setAllEditable(true);
        resetDropDowns();
    }

    private void resetDropDowns() {
//        observationDetail.reset();
        measured.reset();
        qcApplied.reset();
    }

    public void setEditing(boolean isEditing) {
        editing = isEditing;
    }

    interface VariablePanelUiBinder extends UiBinder<HTMLPanel, RequiredVariablePanel> {
    }

    private static VariablePanelUiBinder ourUiBinder = GWT.create(VariablePanelUiBinder.class);

    public RequiredVariablePanel(String variableStdName) {

        samplingInstrument = new SuggestBox(instrumentSuggestOracle);
        analyzingInstrument = new SuggestBox(instrumentSuggestOracle);
        samplingInstrument.getValueBox().addClickHandler(new ClickHandler() {
            @Override
            public void onClick(ClickEvent event) {
                GWT.log("click samplebox:"+event.getNativeEvent().getType());
                if ( samplingInstrument.isSuggestionListShowing()) {
                    ((SuggestBox.DefaultSuggestionDisplay)samplingInstrument.getSuggestionDisplay()).hideSuggestions();
                }
            }
        });
        analyzingInstrument.getValueBox().addClickHandler(new ClickHandler() {
            @Override
            public void onClick(ClickEvent event) {
                if ( analyzingInstrument.isSuggestionListShowing()) {
                    ((SuggestBox.DefaultSuggestionDisplay)analyzingInstrument.getSuggestionDisplay()).hideSuggestions();
                }
            }
        });
        observationType = new SuggestBox(observationTypeSuggestOracle);
        observationType.getValueBox().addClickHandler(new ClickHandler() {
            @Override
            public void onClick(ClickEvent event) {
                if ( observationType.isSuggestionListShowing()) {
                    ((SuggestBox.DefaultSuggestionDisplay)observationType.getSuggestionDisplay()).hideSuggestions();
                }
            }
        });

        initWidget(ourUiBinder.createAndBindUi(this));

        fullVariableName.setText(variableStdName);
        fullVariableName.setEnabled(false);

        List<String> detailNames = new ArrayList<String>();
        List<String> detailValues = new ArrayList<String>();
        detailNames.add("in-situ observation");
        detailValues.add("in-situ observation");
        detailNames.add("manipulation condition");
        detailValues.add("manipulation condition");
        detailNames.add("response variable");
        detailValues.add("response variable");
//        observationDetail.init("Pick One ", detailNames, detailValues);

        List<String> measuredNames = new ArrayList<String>();
        List<String> measuredValues = new ArrayList<String>();
        measuredNames.add("Measured");
        measuredValues.add("Measured");
        measuredNames.add("Calculated");
        measuredValues.add("Calculated");
        measured.init("Measured or Calculated ", measuredNames, measuredValues);

        // qcApplied
        List<String> qcAppliedNames = new ArrayList<String>();
        List<String> qcAppliedValues = new ArrayList<String>();
        qcAppliedNames.add("Yes ");
        qcAppliedValues.add("yes");
        qcAppliedNames.add("No ");
        qcAppliedValues.add("No");
        qcApplied.init("Yes or No ", qcAppliedNames, qcAppliedValues);

        analyzingInformationForm.setVisible(false); // XXX hide this for now
    }

    private void setAllEditable(boolean editable) {
        abbreviation.setEnabled(editable);
        observationType.setEnabled(editable);
//        manipulationMethod.setEnabled(editable);
//        observationDetail.setEnabled(editable);
        units.setEnabled(editable);
//        measured.setEnabled(editable);
        calculationMethod.setEnabled(editable);
        samplingInstrument.setEnabled(editable);
        analyzingInstrument.setEnabled(editable);
        detailedInformation.setEnabled(editable);
        fieldReplicate.setEnabled(editable);
        uncertainty.setEnabled(editable);
//        qcApplied.setEnabled(editable);
        researcherName.setEnabled(editable);
        researcherInstitution.setEnabled(editable);
        fullVariableName.setEnabled(editable);
        referenceMethod.setEnabled(editable);
//        biologicalSubject.setEnabled(editable);
//        duration.setEnabled(editable);
//        lifeStage.setEnabled(editable);
//        speciesIdCode.setEnabled(editable);

        qcSchemeName.setEnabled(editable);
        qcVariableName.setEnabled(editable);
        sopChanges.setEnabled(editable);
        collectionMethod.setEnabled(editable);
        analyzingInformation.setEnabled(editable);
    }
    public void show(Variable variable, boolean editable) {
        setAllEditable(editable);
        editing = editable;
        if ( editable ) {
            displayedVariable = variable;
        } else {
            editVariable = getGenericVariable();
        }
        show(variable);
    }
    public void show(Variable variable) {
        if ( variable.getAbbreviation() != null ) {
            abbreviation.setText(variable.getAbbreviation());
        }
//        if ( variable.getObservationDetail() != null ) {
//            observationDetail.setSelected(variable.getObservationDetail());
//        }
//        if ( variable.getManipulationMethod() != null ) {
//            manipulationMethod.setText(variable.getManipulationMethod());
//        }
        if ( variable.getObservationType() != null ) {
            observationType.setText(variable.getObservationType());
        }
        if ( variable.getUnits() != null ) {
            units.setText(variable.getUnits());
        }
        if ( variable.getMeasured() != null ) {
            String fixedValue = CommonVariablePanel.fixMeasured(variable.getMeasured());
            measured.setSelected(fixedValue);
        }
        if ( variable.getSamplingInstrument() != null ) {
            samplingInstrument.setText(variable.getSamplingInstrument());
        }
        if ( variable.getAnalyzingInstrument() != null ) {
            analyzingInstrument.setText(variable.getAnalyzingInstrument());
        }
        if ( variable.getCalculationMethod() != null ) {
            calculationMethod.setText(variable.getCalculationMethod());
        }
        if ( variable.getDetailedInformation() != null ) {
            detailedInformation.setText(variable.getDetailedInformation());
        }
        if ( variable.getFieldReplicate() != null ) {
            fieldReplicate.setText(variable.getFieldReplicate());
        }
        if ( variable.getUncertainty() != null ) {
            uncertainty.setText(variable.getUncertainty());
        }
        if ( variable.getQcApplied() != null ) {
            qcApplied.setSelected(variable.getQcApplied());
        }
        if ( variable.getResearcherName() != null ) {
            researcherName.setText(variable.getResearcherName());
        }
        if ( variable.getResearcherInstitution() != null ) {
            researcherInstitution.setText(variable.getResearcherInstitution());
        }
        if ( variable.getFullVariableName() != null ) {
            fullVariableName.setText(variable.getFullVariableName());
        }
        if ( variable.getReferenceMethod() != null ) {
            referenceMethod.setText(variable.getReferenceMethod());
        }
//        if ( variable.getBiologicalSubject() != null ) {
//            biologicalSubject.setText(variable.getBiologicalSubject());
//        }
//        if ( variable.getDuration() != null ) {
//            duration.setText(variable.getDuration());
//        }
//        if ( variable.getLifeStage() != null ) {
//            lifeStage.setText(variable.getLifeStage());
//        }
//        if ( variable.getSpeciesIdCode() != null ) {
//            speciesIdCode.setText(variable.getSpeciesIdCode());
//        }

        if ( variable.getQcSchemeName() != null ) {
            qcSchemeName.setText(variable.getQcSchemeName());
        }
        if ( variable.getQcVariableName() != null ) {
            qcVariableName.setText(variable.getQcVariableName());
        }
        if ( variable.getSopChanges() != null ) {
            sopChanges.setText(variable.getSopChanges());
        }
        if ( variable.getCollectionMethod() != null ) {
            collectionMethod.setText(variable.getCollectionMethod());
        }
        if ( variable.getAnalyzingInformation() != null ) {
            analyzingInformation.setText(variable.getAnalyzingInformation());
        }
    }

    public Variable getGenericVariable() {

        Variable commonVariable = displayedVariable != null ? displayedVariable : new Variable();

        fillGenericVariable(commonVariable);

        return commonVariable;

    }
    public Variable fillGenericVariable(Variable commonVariable) {
        commonVariable.setAbbreviation(abbreviation.getText());
        commonVariable.setObservationType(observationType.getText());
//        commonVariable.setManipulationMethod(manipulationMethod.getText());
//        commonVariable.setObservationDetail(observationDetail.getValue());
        commonVariable.setUnits(units.getText());
        commonVariable.setMeasured(measured.getValue());
        commonVariable.setSamplingInstrument(samplingInstrument.getText());
        commonVariable.setAnalyzingInstrument(analyzingInstrument.getText());
        commonVariable.setCalculationMethod(calculationMethod.getValue());
        commonVariable.setDetailedInformation(detailedInformation.getText());
        commonVariable.setFieldReplicate(fieldReplicate.getText());
        commonVariable.setUncertainty(uncertainty.getText());
        commonVariable.setQcApplied(qcApplied.getValue());
        commonVariable.setResearcherName(researcherName.getText());
        commonVariable.setResearcherInstitution(researcherInstitution.getText());
        commonVariable.setFullVariableName(fullVariableName.getText());
        commonVariable.setReferenceMethod(referenceMethod.getText());
//        commonVariable.setBiologicalSubject(biologicalSubject.getText());
//        commonVariable.setDuration(duration.getText());
//        commonVariable.setLifeStage(lifeStage.getText());
//        commonVariable.setSpeciesIdCode(speciesIdCode.getText());

        commonVariable.setQcSchemeName(qcSchemeName.getText());
        commonVariable.setQcVariableName(qcVariableName.getText());
        commonVariable.setSopChanges(sopChanges.getText());
        commonVariable.setCollectionMethod(collectionMethod.getText());
        commonVariable.setAnalyzingInformation(analyzingInformation.getText());

        if ( editing ) {
            commonVariable.setPosition(editIndex);
        }
        return commonVariable;
    }

    public boolean isDirty(Variable original) {
        return hasContent() && ! getGenericVariable().equals(original);
    }

    public boolean hasContent() {
        boolean hasContent = false;
        if (!abbreviation.getText().isEmpty() ) {
            hasContent = true;
        }
        if (!observationType.getText().isEmpty() ) {
            hasContent = true;
        }
//        if (!manipulationMethod.getText().isEmpty() ) {
//            hasContent = true;
//        }
        if (!units.getText().isEmpty() ) {
            hasContent = true;
        }
        if (!samplingInstrument.getText().isEmpty() ) {
            hasContent = true;
        }
        if (!analyzingInstrument.getText().isEmpty() ) {
            hasContent = true;
        }
        if (!calculationMethod.getText().isEmpty() ) {
            hasContent = true;
        }
        if (!detailedInformation.getText().isEmpty() ) {
            hasContent = true;
        }
        if (!fieldReplicate.getText().isEmpty() ) {
            hasContent = true;
        }
        if (!uncertainty.getText().isEmpty() ) {
            hasContent = true;
        }
        if (qcApplied.getValue() != null && !qcApplied.getValue().isEmpty() ) {
            hasContent = true;
        }
        if (!researcherName.getText().isEmpty() ) {
            hasContent = true;
        }
        if (!researcherInstitution.getText().isEmpty() ) {
            hasContent = true;
        }
        // Required variables have fixed full (standard) names
//        if (!fullVariableName.getText().isEmpty() ) {
//            hasContent = true;
//        }
        if (!referenceMethod.getText().isEmpty() ) {
            hasContent = true;
        }
        if (!qcSchemeName.getText().isEmpty() ) {
            hasContent = true;
        }
        if (!qcVariableName.getText().isEmpty() ) {
            hasContent = true;
        }
        if (!sopChanges.getText().isEmpty() ) {
            hasContent = true;
        }
        if (!collectionMethod.getText().isEmpty() ) {
            hasContent = true;
        }
        if (!analyzingInformation.getText().isEmpty() ) {
            hasContent = true;
        }

        return hasContent;
    }

    @UiHandler("showObservationListButton")
    public void onObservationListClick(ClickEvent clickEvent) {
        NativeEvent nevent = clickEvent.getNativeEvent();
        OAPMetadataEditor.logToConsole("ShowObs:"+nevent.toString());
        String type = nevent.getType();
        if ( observationType.isSuggestionListShowing()) {
            observationType.hideSuggestionList();
        } else {
            observationType.showSuggestionList();
        }
    }

    @UiHandler("showSamplingInstrumentListButton")
    public void onSamplingIntrumentListClick(ClickEvent clickEvent) {
        samplingInstrument.showSuggestionList();
    }

    @UiHandler("showAnalyzingInstrumentListButton")
    public void onAnalyzingIntrumentListClick(ClickEvent clickEvent) {
        analyzingInstrument.showSuggestionList();
    }

    public boolean valid() {
        String valid = String.valueOf(form.validate());
        if (valid.equals("false") ||
                valid.equals("0")) {
            return false;
        } else {
            return true;
        }
    }

//
//    // 004 In-situ observation / manipulation condition / response variable
//    @UiField
//    ButtonDropDown observationDetail;
//
//    // 006 Measured or calculated
//    @UiField
//    ButtonDropDown measured;

    @UiHandler({"abbreviation","units","calculationMethod",
            "detailedInformation","fieldReplicate","uncertainty",
            "researcherName","researcherInstitution","referenceMethod",
//            "manipulationMethod","biologicalSubject","duration","lifeStage", "speciesIdCode",
            "qcSchemeName", "qcVariableName","sopChanges", "collectionMethod", "analyzingInformation"})
    public void onChange(ChangeEvent event) {
//        OAPMetadataEditor.debugLog("getsource: "+event.getSource());
//        save.setEnabled(true);
    }
    @UiHandler({"observationType","samplingInstrument",
            "analyzingInstrument", "fullVariableName"})
    public void onValueChange(ValueChangeEvent<String> event) {
//        OAPMetadataEditor.debugLog("Here be the new value:" + event.getValue());
//        save.setEnabled(true);
    }

}